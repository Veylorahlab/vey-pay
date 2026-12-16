"""SQLite storage. One connection per call site, WAL mode, short transactions."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rates (
    currency TEXT PRIMARY KEY,
    rate TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    webhook_url TEXT NOT NULL DEFAULT '',
    webhook_secret TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    last_used_at INTEGER,
    revoked_at INTEGER
);

CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY,
    api_key_id INTEGER REFERENCES api_keys(id),
    source TEXT NOT NULL DEFAULT 'api',
    address TEXT NOT NULL UNIQUE,
    address_index INTEGER NOT NULL UNIQUE,
    amount_atomic INTEGER NOT NULL CHECK (amount_atomic > 0),
    fiat_amount TEXT,
    fiat_currency TEXT,
    rate TEXT,
    description TEXT NOT NULL DEFAULT '',
    external_id TEXT NOT NULL DEFAULT '',
    metadata TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    confirmations_required INTEGER NOT NULL,
    received_atomic INTEGER NOT NULL DEFAULT 0,
    confirmed_atomic INTEGER NOT NULL DEFAULT 0,
    paid_after_expiry INTEGER NOT NULL DEFAULT 0,
    created_height INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    seen_at INTEGER,
    confirmed_at INTEGER,
    finalized_at INTEGER,
    webhook_url TEXT NOT NULL DEFAULT '',
    success_url TEXT NOT NULL DEFAULT '',
    cancel_url TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT
);
CREATE INDEX IF NOT EXISTS invoices_open ON invoices(finalized_at) WHERE finalized_at IS NULL;
CREATE INDEX IF NOT EXISTS invoices_created ON invoices(created_at);
CREATE INDEX IF NOT EXISTS invoices_external ON invoices(api_key_id, external_id);
CREATE UNIQUE INDEX IF NOT EXISTS invoices_idem ON invoices(api_key_id, source, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS payments (
    invoice_id TEXT NOT NULL REFERENCES invoices(id),
    txid TEXT NOT NULL,
    amount_atomic INTEGER NOT NULL,
    height INTEGER NOT NULL DEFAULT 0,
    confirmations INTEGER NOT NULL DEFAULT 0,
    countable INTEGER NOT NULL DEFAULT 1,
    first_seen_at INTEGER NOT NULL,
    PRIMARY KEY (invoice_id, txid)
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(id),
    event TEXT NOT NULL,
    url TEXT NOT NULL,
    payload TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at INTEGER,
    delivered_at INTEGER,
    last_status INTEGER,
    last_error TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS webhook_due ON webhook_deliveries(next_attempt_at)
    WHERE next_attempt_at IS NOT NULL;

CREATE TABLE IF NOT EXISTS payment_links (
    id TEXT PRIMARY KEY,
    api_key_id INTEGER REFERENCES api_keys(id),
    title TEXT NOT NULL,
    amount_atomic INTEGER,
    fiat_amount TEXT,
    fiat_currency TEXT,
    success_url TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS shopify_orders (
    order_id INTEGER PRIMARY KEY,
    order_name TEXT NOT NULL DEFAULT '',
    confirmation_number TEXT NOT NULL DEFAULT '',
    invoice_id TEXT REFERENCES invoices(id),
    marked_paid_at INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at INTEGER,
    last_error TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);
"""


class Database:
    def __init__(self, path: str):
        self.path = path

    def init(self) -> None:
        new = self.path != ":memory:" and not os.path.exists(self.path)
        if new:
            # Create the file owner-only before SQLite opens it.
            os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
        conn = self.connect()
        try:
            conn.executescript(SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
        finally:
            conn.close()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A write transaction that takes the write lock up front."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()
