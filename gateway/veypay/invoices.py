"""Invoices: creation, the status rules, and JSON views."""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from decimal import Decimal

from . import money
from .config import Settings
from .db import Database
from .security import check_url, new_id
from .uri import build_uri
from .wallet import WalletRPC

PENDING = "pending"
SEEN = "seen"
CONFIRMED = "confirmed"
OVERPAID = "overpaid"
UNDERPAID = "underpaid"
EXPIRED = "expired"
STATUSES = (PENDING, SEEN, CONFIRMED, OVERPAID, UNDERPAID, EXPIRED)
PAID_STATUSES = (CONFIRMED, OVERPAID)

MAX_METADATA_BYTES = 4096


class InvoiceError(ValueError):
    """A request that cannot be turned into an invoice."""


@dataclass(frozen=True)
class Payment:
    txid: str
    amount_atomic: int
    height: int  # 0 = in the pool
    confirmations: int
    countable: bool = True


@dataclass(frozen=True)
class Assessment:
    status: str
    received_atomic: int
    confirmed_atomic: int
    final: bool


def assess(*, amount_atomic: int, required: int, expires_at: int, payments: list[Payment],
           now: int, tolerance: int = 0, finality_extra: int = 10,
           late_seconds: int = 86400) -> Assessment:
    """Work out an invoice's status from the payments the wallet reports right now.

    The function is pure: the monitor calls it on every poll with a fresh view
    of the wallet, so a payment that disappears in a reorg simply stops being
    counted and the status moves back.
    """
    counted = [p for p in payments if p.countable]
    received = sum(p.amount_atomic for p in counted)
    deep = [p for p in counted if p.confirmations >= required]
    confirmed = sum(p.amount_atomic for p in deep)
    target = max(amount_atomic - tolerance, 1)

    if confirmed >= target:
        status = OVERPAID if confirmed > amount_atomic else CONFIRMED
    elif received >= target:
        status = SEEN
    elif received > 0:
        status = UNDERPAID
    elif now >= expires_at:
        status = EXPIRED
    else:
        status = PENDING

    if status in PAID_STATUSES:
        # Stop watching once every counted payment is buried well past the threshold.
        final = all(p.confirmations >= required + finality_extra for p in counted)
    elif status in (EXPIRED, UNDERPAID):
        settled = all(p.confirmations >= required + finality_extra for p in counted)
        final = now >= expires_at + late_seconds and settled and not any(
            not p.countable for p in payments)
    else:
        final = False
    return Assessment(status, received, confirmed, final)


def get_rates(db: Database) -> dict[str, Decimal]:
    with db.read() as conn:
        rows = conn.execute("SELECT currency, rate FROM rates ORDER BY currency").fetchall()
    return {row["currency"]: Decimal(row["rate"]) for row in rows}


def set_rate(db: Database, currency: str, rate: str | None) -> None:
    """Set (or with ``None`` remove) the merchant's rate: fiat units per 1 VEY."""
    currency = money.normalise_currency(currency)
    with db.tx() as conn:
        if rate is None:
            conn.execute("DELETE FROM rates WHERE currency = ?", (currency,))
        else:
            value = money.parse_rate(rate)
            conn.execute(
                "INSERT INTO rates(currency, rate, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(currency) DO UPDATE SET rate = excluded.rate, "
                "updated_at = excluded.updated_at",
                (currency, format(value, "f"), int(time.time())),
            )


def resolve_amount(db: Database, *, amount_vey=None, amount_atomic=None, fiat_amount=None,
                   currency=None) -> dict:
    """Turn the caller's price into atomic units. Exactly one way of pricing is allowed."""
    given = [x is not None for x in (amount_vey, amount_atomic, fiat_amount)]
    if sum(given) != 1:
        raise InvoiceError("give exactly one of amount_vey, amount_atomic or fiat_amount")
    try:
        if amount_vey is not None:
            return {"amount_atomic": money.parse_vey(amount_vey)}
        if amount_atomic is not None:
            if isinstance(amount_atomic, str) and amount_atomic.isdigit():
                amount_atomic = int(amount_atomic)
            return {"amount_atomic": money.check_atomic(amount_atomic)}
        if not currency:
            raise InvoiceError("currency is required with fiat_amount")
        code = money.normalise_currency(currency)
        if code == "VEY":
            return {"amount_atomic": money.parse_vey(fiat_amount)}
        rate = get_rates(db).get(code)
        if rate is None:
            raise InvoiceError(
                f"no exchange rate is set for {code}; the merchant sets rates in the "
                "VEY Pay admin page"
            )
        fiat = money._decimal(fiat_amount, "fiat_amount")
        return {
            "amount_atomic": money.fiat_to_atomic(fiat, rate),
            "fiat_amount": format(fiat, "f"),
            "fiat_currency": code,
            "rate": format(rate, "f"),
        }
    except money.AmountError as exc:
        raise InvoiceError(str(exc)) from exc


def _clean_text(value, what: str, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvoiceError(f"{what} must be text")
    value = "".join(ch for ch in value if ch.isprintable()).strip()
    if len(value) > limit:
        raise InvoiceError(f"{what} is longer than {limit} characters")
    return value


async def create_invoice(db: Database, wallet: WalletRPC, settings: Settings, *,
                         api_key_id: int | None, source: str = "api", amount: dict,
                         description=None, external_id=None, metadata=None,
                         expires_in: int | None = None, confirmations: int | None = None,
                         webhook_url=None, success_url=None, cancel_url=None,
                         idempotency_key: str | None = None) -> sqlite3.Row:
    description = _clean_text(description, "description", 200)
    external_id = _clean_text(external_id, "external_id", 120)
    idempotency_key = _clean_text(idempotency_key, "Idempotency-Key", 120) or None
    metadata = {} if metadata is None else metadata
    if not isinstance(metadata, dict):
        raise InvoiceError("metadata must be an object")
    metadata_json = json.dumps(metadata, separators=(",", ":"), sort_keys=True)
    if len(metadata_json.encode()) > MAX_METADATA_BYTES:
        raise InvoiceError(f"metadata is larger than {MAX_METADATA_BYTES} bytes")
    if expires_in is None:
        expires_in = settings.invoice_expiry_minutes * 60
    if isinstance(expires_in, bool) or not isinstance(expires_in, int) or not (
            300 <= expires_in <= 30 * 86400):
        raise InvoiceError("expires_in must be between 300 seconds and 30 days")
    if confirmations is None:
        confirmations = settings.confirmations
    if isinstance(confirmations, bool) or not isinstance(confirmations, int) or not (
            1 <= confirmations <= 1000):
        raise InvoiceError("confirmations must be between 1 and 1000")
    try:
        webhook_url = check_url(webhook_url or "", "webhook_url",
                                allow_http=settings.webhook_allow_http)
        success_url = check_url(success_url or "", "success_url")
        cancel_url = check_url(cancel_url or "", "cancel_url")
    except ValueError as exc:
        raise InvoiceError(str(exc)) from exc

    if idempotency_key:
        existing = find_idempotent(db, api_key_id, source, idempotency_key)
        if existing is not None:
            return existing

    invoice_id = new_id()
    address, index = await wallet.create_address(settings.account_index, f"veypay:{invoice_id}")
    height = await wallet.get_height()
    now = int(time.time())
    try:
        with db.tx() as conn:
            conn.execute(
                "INSERT INTO invoices(id, api_key_id, source, address, address_index, "
                "amount_atomic, fiat_amount, fiat_currency, rate, description, external_id, "
                "metadata, confirmations_required, created_height, created_at, expires_at, "
                "webhook_url, success_url, cancel_url, idempotency_key) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (invoice_id, api_key_id, source, address, index, amount["amount_atomic"],
                 amount.get("fiat_amount"), amount.get("fiat_currency"), amount.get("rate"),
                 description, external_id, metadata_json, confirmations, height, now,
                 now + expires_in, webhook_url, success_url, cancel_url, idempotency_key),
            )
    except sqlite3.IntegrityError:
        # Lost a race on the idempotency key: hand back the winner.
        existing = find_idempotent(db, api_key_id, source, idempotency_key or "")
        if existing is None:
            raise
        return existing
    return get_invoice(db, invoice_id)


def find_idempotent(db: Database, api_key_id: int | None, source: str,
                    key: str) -> sqlite3.Row | None:
    with db.read() as conn:
        return conn.execute(
            "SELECT * FROM invoices WHERE api_key_id IS ? AND source = ? AND idempotency_key = ?",
            (api_key_id, source, key),
        ).fetchone()


def get_invoice(db: Database, invoice_id: str) -> sqlite3.Row | None:
    with db.read() as conn:
        return conn.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()


def get_payments(db: Database, invoice_id: str) -> list[sqlite3.Row]:
    with db.read() as conn:
        return conn.execute(
            "SELECT * FROM payments WHERE invoice_id = ? ORDER BY first_seen_at, txid",
            (invoice_id,),
        ).fetchall()


def payment_url(settings: Settings, invoice_id: str) -> str:
    return f"{settings.public_url}/pay/{invoice_id}"


def invoice_view(settings: Settings, row: sqlite3.Row, payments: list[sqlite3.Row]) -> dict:
    """The invoice as returned by the API and sent in webhooks.

    Atomic amounts are strings because they can exceed what JSON numbers hold
    safely in some languages.
    """
    due = max(row["amount_atomic"] - row["received_atomic"], 0)
    counted = [p for p in payments if p["countable"]]
    return {
        "id": row["id"],
        "status": row["status"],
        "paid": row["status"] in PAID_STATUSES,
        "amount_vey": money.format_vey(row["amount_atomic"]),
        "amount_atomic": str(row["amount_atomic"]),
        "received_atomic": str(row["received_atomic"]),
        "confirmed_atomic": str(row["confirmed_atomic"]),
        "due_atomic": str(due),
        "due_vey": money.format_vey(due),
        "fiat_amount": row["fiat_amount"],
        "fiat_currency": row["fiat_currency"],
        "rate": row["rate"],
        "address": row["address"],
        "uri": build_uri(row["address"], due or row["amount_atomic"], row["description"]),
        "payment_url": payment_url(settings, row["id"]),
        "description": row["description"],
        "external_id": row["external_id"],
        "metadata": json.loads(row["metadata"]),
        "confirmations_required": row["confirmations_required"],
        "confirmations": min((p["confirmations"] for p in counted), default=0),
        "paid_after_expiry": bool(row["paid_after_expiry"]),
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "seen_at": row["seen_at"],
        "confirmed_at": row["confirmed_at"],
        "success_url": row["success_url"],
        "cancel_url": row["cancel_url"],
        "payments": [
            {
                "txid": p["txid"],
                "amount_atomic": str(p["amount_atomic"]),
                "confirmations": p["confirmations"],
                "height": p["height"],
                "counted": bool(p["countable"]),
            }
            for p in payments
        ],
    }


def public_view(settings: Settings, row: sqlite3.Row, payments: list[sqlite3.Row]) -> dict:
    """The subset shown to the payer on the hosted payment page."""
    full = invoice_view(settings, row, payments)
    keep = ("id", "status", "paid", "amount_vey", "due_vey", "received_atomic", "address",
            "uri", "description", "fiat_amount", "fiat_currency", "confirmations_required",
            "confirmations", "expires_at", "success_url", "cancel_url")
    view = {key: full[key] for key in keep}
    view["received_vey"] = money.format_vey(row["received_atomic"])
    return view
