"""Signed webhook delivery with retries."""

from __future__ import annotations

import json
import logging
import sqlite3
import time

import httpx

from . import __version__
from .config import Settings
from .db import Database
from .invoices import invoice_view
from .security import new_id, sign_webhook

log = logging.getLogger("veypay.webhooks")

SIGNATURE_HEADER = "X-VeyPay-Signature"
EVENT_ID_HEADER = "X-VeyPay-Event-Id"


def retry_delay(attempts: int) -> int:
    """Seconds to wait after the given number of failed attempts (capped at 6 hours)."""
    return min(30 * 2 ** max(attempts - 1, 0), 6 * 3600)


def enqueue(conn: sqlite3.Connection, settings: Settings, invoice_id: str, *,
            previous_status: str | None, now: int | None = None) -> str | None:
    """Queue an ``invoice.<status>`` event inside the caller's transaction."""
    now = int(time.time()) if now is None else now
    row = conn.execute(
        "SELECT i.*, k.webhook_url AS key_webhook_url, k.revoked_at AS key_revoked_at "
        "FROM invoices i LEFT JOIN api_keys k ON k.id = i.api_key_id WHERE i.id = ?",
        (invoice_id,),
    ).fetchone()
    url = row["webhook_url"] or (row["key_webhook_url"] or "")
    if not url or row["api_key_id"] is None or row["key_revoked_at"] is not None:
        return None
    payments = conn.execute(
        "SELECT * FROM payments WHERE invoice_id = ? ORDER BY first_seen_at, txid",
        (invoice_id,),
    ).fetchall()
    event_id = "evt_" + new_id()
    payload = {
        "id": event_id,
        "type": f"invoice.{row['status']}",
        "created": now,
        "previous_status": previous_status,
        "data": invoice_view(settings, row, payments),
    }
    conn.execute(
        "INSERT INTO webhook_deliveries(id, invoice_id, event, url, payload, next_attempt_at, "
        "created_at) VALUES (?,?,?,?,?,?,?)",
        (event_id, invoice_id, payload["type"], url,
         json.dumps(payload, separators=(",", ":")), now, now),
    )
    return event_id


async def deliver_due(db: Database, settings: Settings, now: int | None = None,
                      transport: httpx.AsyncBaseTransport | None = None) -> int:
    """Send every delivery that is due. Returns the number delivered."""
    now = int(time.time()) if now is None else now
    with db.read() as conn:
        due = conn.execute(
            "SELECT d.*, k.webhook_secret FROM webhook_deliveries d "
            "JOIN invoices i ON i.id = d.invoice_id "
            "JOIN api_keys k ON k.id = i.api_key_id "
            "WHERE d.next_attempt_at IS NOT NULL AND d.next_attempt_at <= ? "
            "ORDER BY d.created_at LIMIT 50",
            (now,),
        ).fetchall()
    if not due:
        return 0
    delivered = 0
    async with httpx.AsyncClient(timeout=settings.webhook_timeout, follow_redirects=False,
                                 transport=transport, trust_env=False) as client:
        for row in due:
            body = row["payload"].encode()
            status, error = None, ""
            try:
                response = await client.post(row["url"], content=body, headers={
                    "Content-Type": "application/json",
                    "User-Agent": f"VEY-Pay/{__version__}",
                    SIGNATURE_HEADER: sign_webhook(row["webhook_secret"], body, int(time.time())),
                    EVENT_ID_HEADER: row["id"],
                })
                status = response.status_code
                if not 200 <= status < 300:
                    error = f"HTTP {status}"
            except httpx.HTTPError as exc:
                error = type(exc).__name__
            attempts = row["attempts"] + 1
            with db.tx() as conn:
                if not error:
                    delivered += 1
                    conn.execute(
                        "UPDATE webhook_deliveries SET attempts = ?, delivered_at = ?, "
                        "next_attempt_at = NULL, last_status = ?, last_error = '' WHERE id = ?",
                        (attempts, now, status, row["id"]),
                    )
                else:
                    give_up = attempts >= settings.webhook_max_attempts
                    conn.execute(
                        "UPDATE webhook_deliveries SET attempts = ?, next_attempt_at = ?, "
                        "last_status = ?, last_error = ? WHERE id = ?",
                        (attempts, None if give_up else now + retry_delay(attempts), status,
                         error, row["id"]),
                    )
                    log.warning("webhook %s to invoice %s failed (%s), attempt %d%s",
                                row["event"], row["invoice_id"][:8], error, attempts,
                                ", giving up" if give_up else "")
    return delivered


def retry_now(db: Database, delivery_id: str) -> bool:
    """Make a delivery due immediately (admin 'send again')."""
    with db.tx() as conn:
        cur = conn.execute(
            "UPDATE webhook_deliveries SET next_attempt_at = ?, delivered_at = NULL "
            "WHERE id = ?", (int(time.time()), delivery_id))
        return cur.rowcount == 1
