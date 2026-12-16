"""REST API (``/api/v1``). Authenticated with ``Authorization: Bearer <API key>``."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr

from . import __version__, invoices, money
from .security import check_url, hash_api_key, new_id
from .wallet import WalletError

router = APIRouter(prefix="/api/v1")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def require_key(request: Request, authorization: Annotated[str | None, Header()] = None):
    state = request.app.state
    ip = client_ip(request)
    scheme, _, token = (authorization or "").partition(" ")
    row = None
    if scheme.lower() == "bearer" and token:
        with state.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_hash = ? AND revoked_at IS NULL",
                (hash_api_key(token.strip()),),
            ).fetchone()
    if row is None:
        if not state.limiter.allow("auth-fail", ip, 20):
            raise ApiError(429, "rate_limited", "too many failed attempts, slow down")
        raise ApiError(401, "unauthorized", "missing or invalid API key")
    if not state.limiter.allow("api", str(row["id"]), state.settings.rate_limit_api):
        raise ApiError(429, "rate_limited", "too many requests, slow down")
    now = int(time.time())
    if (row["last_used_at"] or 0) < now - 60:
        with state.db.tx() as conn:
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (now, row["id"]))
    return row


Key = Annotated[object, Depends(require_key)]


class InvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_vey: StrictStr | None = None
    amount_atomic: StrictStr | StrictInt | None = None
    fiat_amount: StrictStr | None = None
    currency: StrictStr | None = None
    description: StrictStr | None = None
    external_id: StrictStr | None = None
    metadata: dict | None = None
    expires_in: StrictInt | None = None
    confirmations: StrictInt | None = None
    webhook_url: StrictStr | None = None
    success_url: StrictStr | None = None
    cancel_url: StrictStr | None = None


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: StrictStr
    amount_vey: StrictStr | None = None
    fiat_amount: StrictStr | None = None
    currency: StrictStr | None = None
    success_url: StrictStr | None = None


def _view(request: Request, row) -> dict:
    state = request.app.state
    return invoices.invoice_view(state.settings, row, invoices.get_payments(state.db, row["id"]))


def _own_invoice(request: Request, key, invoice_id: str):
    row = invoices.get_invoice(request.app.state.db, invoice_id)
    if row is None or row["api_key_id"] != key["id"]:
        raise ApiError(404, "not_found", "no such invoice")
    return row


@router.get("/health")
async def health():
    return {"status": "ok", "version": __version__}


@router.get("/status")
async def status(request: Request, key: Key):
    """Wallet connectivity as seen by the gateway."""
    state = request.app.state
    try:
        version = await state.wallet.get_version()
        height = await state.wallet.get_height()
        view_only = await state.wallet.is_view_only()
    except WalletError:
        raise ApiError(503, "wallet_unavailable", "the wallet RPC is not reachable") from None
    return {"wallet": "ok", "height": height, "view_only": view_only,
            "network": version.get("network"), "version": __version__}


@router.get("/rates")
async def rates(request: Request, key: Key):
    """The merchant's own exchange rates: units of currency per 1 VEY."""
    current = invoices.get_rates(request.app.state.db)
    return {"rates": {code: format(rate, "f") for code, rate in current.items()}}


@router.post("/invoices", status_code=201)
async def create_invoice(request: Request, body: InvoiceIn, key: Key,
                         idempotency_key: Annotated[str | None, Header()] = None):
    state = request.app.state
    try:
        amount = invoices.resolve_amount(
            state.db, amount_vey=body.amount_vey, amount_atomic=body.amount_atomic,
            fiat_amount=body.fiat_amount, currency=body.currency)
        row = await invoices.create_invoice(
            state.db, state.wallet, state.settings, api_key_id=key["id"], amount=amount,
            description=body.description, external_id=body.external_id,
            metadata=body.metadata, expires_in=body.expires_in,
            confirmations=body.confirmations, webhook_url=body.webhook_url,
            success_url=body.success_url, cancel_url=body.cancel_url,
            idempotency_key=idempotency_key)
    except invoices.InvoiceError as exc:
        raise ApiError(422, "invalid_request", str(exc)) from None
    except WalletError:
        raise ApiError(503, "wallet_unavailable", "the wallet RPC is not reachable") from None
    return _view(request, row)


@router.get("/invoices")
async def list_invoices(request: Request, key: Key, status: str | None = None,
                        external_id: str | None = None, limit: int = 20,
                        before: int | None = None):
    if status is not None and status not in invoices.STATUSES:
        raise ApiError(422, "invalid_request", "unknown status")
    limit = max(1, min(limit, 100))
    sql, args = "SELECT * FROM invoices WHERE api_key_id = ?", [key["id"]]
    if status:
        sql, args = sql + " AND status = ?", [*args, status]
    if external_id:
        sql, args = sql + " AND external_id = ?", [*args, external_id]
    if before is not None:
        sql, args = sql + " AND created_at < ?", [*args, before]
    sql += " ORDER BY created_at DESC, id LIMIT ?"
    with request.app.state.db.read() as conn:
        rows = conn.execute(sql, [*args, limit + 1]).fetchall()
    page = rows[:limit]
    return {
        "invoices": [_view(request, row) for row in page],
        "next_before": page[-1]["created_at"] if len(rows) > limit else None,
    }


@router.get("/invoices/{invoice_id}")
async def get_invoice(request: Request, invoice_id: str, key: Key):
    return _view(request, _own_invoice(request, key, invoice_id))


@router.post("/invoices/{invoice_id}/cancel")
async def cancel_invoice(request: Request, invoice_id: str, key: Key):
    """Expire an unpaid invoice now. Payments that still arrive are tracked as late."""
    row = _own_invoice(request, key, invoice_id)
    if row["status"] != invoices.PENDING:
        raise ApiError(409, "not_cancellable", "only pending invoices can be cancelled")
    now = int(time.time())
    with request.app.state.db.tx() as conn:
        conn.execute("UPDATE invoices SET expires_at = MIN(expires_at, ?) WHERE id = ?",
                     (now, invoice_id))
    return _view(request, invoices.get_invoice(request.app.state.db, invoice_id))


def create_link(db, *, api_key_id, title, amount_vey=None, fiat_amount=None, currency=None,
                success_url=None) -> str:
    title = invoices._clean_text(title, "title", 120)
    if not title:
        raise invoices.InvoiceError("title is required")
    if (amount_vey is None) == (fiat_amount is None):
        raise invoices.InvoiceError("give exactly one of amount_vey or fiat_amount")
    atomic = code = fiat = None
    try:
        if amount_vey is not None:
            atomic = money.parse_vey(amount_vey)
        else:
            code = money.normalise_currency(currency or "")
            fiat = format(money._decimal(fiat_amount, "fiat_amount"), "f")
            if money._decimal(fiat, "fiat_amount") <= 0:
                raise money.AmountError("fiat_amount must be greater than zero")
        success_url = check_url(success_url or "", "success_url")
    except (money.AmountError, ValueError) as exc:
        raise invoices.InvoiceError(str(exc)) from exc
    link_id = new_id(12)
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO payment_links(id, api_key_id, title, amount_atomic, fiat_amount, "
            "fiat_currency, success_url, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (link_id, api_key_id, title, atomic, fiat, code, success_url, int(time.time())),
        )
    return link_id


def link_view(settings, row) -> dict:
    return {
        "id": row["id"],
        "url": f"{settings.public_url}/l/{row['id']}",
        "title": row["title"],
        "amount_vey": money.format_vey(row["amount_atomic"]) if row["amount_atomic"] else None,
        "fiat_amount": row["fiat_amount"],
        "fiat_currency": row["fiat_currency"],
        "success_url": row["success_url"],
        "active": bool(row["active"]),
        "created_at": row["created_at"],
    }


@router.post("/payment-links", status_code=201)
async def post_link(request: Request, body: LinkIn, key: Key):
    state = request.app.state
    try:
        link_id = create_link(state.db, api_key_id=key["id"], title=body.title,
                              amount_vey=body.amount_vey, fiat_amount=body.fiat_amount,
                              currency=body.currency, success_url=body.success_url)
    except invoices.InvoiceError as exc:
        raise ApiError(422, "invalid_request", str(exc)) from None
    with state.db.read() as conn:
        row = conn.execute("SELECT * FROM payment_links WHERE id = ?", (link_id,)).fetchone()
    return link_view(state.settings, row)


@router.get("/payment-links")
async def get_links(request: Request, key: Key):
    state = request.app.state
    with state.db.read() as conn:
        rows = conn.execute(
            "SELECT * FROM payment_links WHERE api_key_id = ? ORDER BY created_at DESC",
            (key["id"],)).fetchall()
    return {"payment_links": [link_view(state.settings, row) for row in rows]}


@router.delete("/payment-links/{link_id}")
async def delete_link(request: Request, link_id: str, key: Key):
    """Deactivate a link. Invoices already created from it are not affected."""
    with request.app.state.db.tx() as conn:
        cur = conn.execute(
            "UPDATE payment_links SET active = 0 WHERE id = ? AND api_key_id = ?",
            (link_id, key["id"]))
    if cur.rowcount != 1:
        raise ApiError(404, "not_found", "no such payment link")
    return {"id": link_id, "active": False}
