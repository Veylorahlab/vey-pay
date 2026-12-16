"""Shopify connector.

Shopify does not let ordinary apps add an on-checkout payment method: that
needs its Payments Apps programme, which is by application and approval only.
The supported route for everyone else, used here, is:

1. the merchant adds a manual payment method (for example "Pay with VEY");
2. Shopify sends the ``orders/create`` webhook to this gateway, which creates
   an invoice for the amount outstanding;
3. a Thank you / Order status page extension links the buyer to the invoice;
4. once the invoice is confirmed the gateway calls ``orderMarkAsPaid`` through
   the GraphQL Admin API.

See docs/shopify.md for the constraints.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import invoices
from .config import Settings
from .db import Database
from .invoices import PAID_STATUSES
from .wallet import WalletError

log = logging.getLogger("veypay.shopify")
router = APIRouter(prefix="/integrations/shopify")

MARK_PAID = """
mutation VeyPayMarkPaid($input: OrderMarkAsPaidInput!) {
  orderMarkAsPaid(input: $input) {
    userErrors { field message }
    order { id displayFinancialStatus }
  }
}
"""
ORDER_STATUS = "query VeyPayOrder($id: ID!) { order(id: $id) { id displayFinancialStatus } }"


def verify_hmac(secret: str, body: bytes, header: str) -> bool:
    """Shopify signs webhooks with the app's client secret (base64 HMAC-SHA256)."""
    expected = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest())
    return hmac.compare_digest(expected, header.strip().encode())


def order_number(value: str) -> int | None:
    """Accept ``12345`` or a ``gid://shopify/Order/12345`` style global ID."""
    match = re.fullmatch(r"(?:gid://shopify/[A-Za-z]+/)?(\d{1,19})", value.strip())
    return int(match.group(1)) if match else None


def wants_vey(order: dict, method: str) -> bool:
    names = order.get("payment_gateway_names") or []
    return any(str(name).strip().lower() == method.strip().lower() for name in names)


@router.post("/webhooks")
async def webhook(request: Request):
    state = request.app.state
    settings: Settings = state.settings
    if not settings.shopify_enabled:
        return JSONResponse({"error": "shopify integration is not configured"}, 404)
    body = await request.body()
    if not verify_hmac(settings.shopify_client_secret, body,
                       request.headers.get("X-Shopify-Hmac-Sha256", "")):
        return JSONResponse({"error": "bad signature"}, 401)
    if request.headers.get("X-Shopify-Shop-Domain", "").lower() != settings.shopify_shop:
        return JSONResponse({"error": "unexpected shop"}, 401)
    if request.headers.get("X-Shopify-Topic", "") != "orders/create":
        return JSONResponse({"ignored": "topic"})
    try:
        order = json.loads(body)
        order_id = int(order["id"])
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"error": "bad payload"}, 400)
    if not wants_vey(order, settings.shopify_payment_method):
        return JSONResponse({"ignored": "payment method"})

    name = str(order.get("name", ""))[:40]
    confirmation = str(order.get("confirmation_number") or "")[:40]
    now = int(time.time())
    with state.db.tx() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO shopify_orders(order_id, order_name, confirmation_number, "
            "created_at) VALUES (?,?,?,?)", (order_id, name, confirmation, now))
        row = conn.execute("SELECT * FROM shopify_orders WHERE order_id = ?",
                           (order_id,)).fetchone()
    if row["invoice_id"]:
        return JSONResponse({"invoice": "exists"})

    total = str(order.get("total_outstanding") or order.get("total_price") or "")
    error = ""
    try:
        amount = invoices.resolve_amount(state.db, fiat_amount=total,
                                         currency=str(order.get("currency", "")))
        invoice = await invoices.create_invoice(
            state.db, state.wallet, settings, api_key_id=None, source="shopify",
            amount=amount, description=f"Order {name}", external_id=f"shopify:{order_id}",
            idempotency_key=str(order_id))
    except invoices.InvoiceError as exc:
        error = str(exc)
    except WalletError:
        # A non-2xx answer makes Shopify send the webhook again later.
        return JSONResponse({"error": "wallet unavailable"}, 503)
    with state.db.tx() as conn:
        if error:
            log.error("cannot create an invoice for Shopify order %s: %s", name, error)
            conn.execute("UPDATE shopify_orders SET last_error = ? WHERE order_id = ?",
                         (error[:300], order_id))
            return JSONResponse({"invoice": "not created"})
        conn.execute("UPDATE shopify_orders SET invoice_id = ?, last_error = '' "
                     "WHERE order_id = ?", (invoice["id"], order_id))
    return JSONResponse({"invoice": "created"})


@router.get("/pay")
async def pay(request: Request, order: str = "", key: str = ""):
    """Where the Thank you page extension sends the buyer.

    The order's confirmation number acts as the access key, so order IDs cannot
    be walked to discover other people's order totals.
    """
    from .pages import _limited, _message  # local import: pages imports nothing from here

    state = request.app.state
    if not state.settings.shopify_enabled:
        return _message(request, "Not found", "This page does not exist.", 404)
    if _limited(request, "public"):
        return _message(request, "Slow down", "Too many requests. Try again in a minute.", 429)
    order_id = order_number(order)
    row = None
    if order_id is not None:
        with state.db.read() as conn:
            row = conn.execute("SELECT * FROM shopify_orders WHERE order_id = ?",
                               (order_id,)).fetchone()
    known = row is not None and bool(row["confirmation_number"]) and hmac.compare_digest(
        row["confirmation_number"].encode(), key.strip().encode())
    if not known:
        # Also shown for unknown orders: the webhook may simply not have arrived yet.
        return _message(request, "Preparing your payment",
                        "Your VEY payment details are being prepared. This page reloads "
                        "by itself. If you paid by another method you can close it.",
                        refresh=5)
    if not row["invoice_id"]:
        return _message(request, "Payment unavailable",
                        "The VEY payment for this order could not be prepared. "
                        "Please contact the shop.", 503)
    return RedirectResponse(f"/pay/{row['invoice_id']}", status_code=303)


class AdminClient:
    """Minimal GraphQL Admin API client using the client credentials grant."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport
        self._token = ""
        self._token_expires = 0.0

    def _client(self) -> httpx.AsyncClient:
        # shopify_api_base exists for tests against a stand-in server only.
        base = self._settings.shopify_api_base or f"https://{self._settings.shopify_shop}"
        return httpx.AsyncClient(timeout=20, transport=self._transport, trust_env=False,
                                 base_url=base)

    async def _access_token(self, client: httpx.AsyncClient) -> str:
        if self._token and time.time() < self._token_expires - 300:
            return self._token
        response = await client.post("/admin/oauth/access_token", data={
            "grant_type": "client_credentials",
            "client_id": self._settings.shopify_client_id,
            "client_secret": self._settings.shopify_client_secret,
        })
        response.raise_for_status()
        data = response.json()
        self._token = data["access_token"]
        self._token_expires = time.time() + int(data.get("expires_in", 3600))
        return self._token

    async def graphql(self, query: str, variables: dict) -> dict:
        async with self._client() as client:
            token = await self._access_token(client)
            response = await client.post(
                f"/admin/api/{self._settings.shopify_api_version}/graphql.json",
                json={"query": query, "variables": variables},
                headers={"X-Shopify-Access-Token": token})
            if response.status_code == 401:
                self._token = ""
            response.raise_for_status()
            data = response.json()
        if data.get("errors"):
            raise RuntimeError(f"GraphQL error: {str(data['errors'])[:200]}")
        return data["data"]

    async def mark_paid(self, order_id: int) -> None:
        gid = f"gid://shopify/Order/{order_id}"
        result = (await self.graphql(MARK_PAID, {"input": {"id": gid}}))["orderMarkAsPaid"]
        if not result["userErrors"]:
            return
        # The merchant may have marked it as paid by hand already.
        order = (await self.graphql(ORDER_STATUS, {"id": gid}))["order"]
        if order and order["displayFinancialStatus"] == "PAID":
            return
        raise RuntimeError("; ".join(e["message"] for e in result["userErrors"])[:200])


def make_task(client: AdminClient):
    async def mark_paid_orders(db: Database, settings: Settings, now: int | None = None) -> int:
        """Mark Shopify orders as paid once their invoice is confirmed."""
        if not settings.shopify_enabled:
            return 0
        now = int(time.time()) if now is None else now
        placeholders = ",".join("?" for _ in PAID_STATUSES)
        with db.read() as conn:
            rows = conn.execute(
                "SELECT s.* FROM shopify_orders s JOIN invoices i ON i.id = s.invoice_id "
                f"WHERE s.marked_paid_at IS NULL AND i.status IN ({placeholders}) "
                "AND (s.next_attempt_at IS NULL OR s.next_attempt_at <= ?) LIMIT 20",
                (*PAID_STATUSES, now)).fetchall()
        done = 0
        for row in rows:
            error = ""
            try:
                await client.mark_paid(row["order_id"])
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as exc:
                error = str(exc)[:300] if isinstance(exc, RuntimeError) else type(exc).__name__
            attempts = row["attempts"] + 1
            with db.tx() as conn:
                if error:
                    log.warning("could not mark Shopify order %s as paid (attempt %d): %s",
                                row["order_name"], attempts, error)
                    conn.execute(
                        "UPDATE shopify_orders SET attempts = ?, next_attempt_at = ?, "
                        "last_error = ? WHERE order_id = ?",
                        (attempts, now + min(60 * 2 ** min(attempts, 10), 6 * 3600), error,
                         row["order_id"]))
                else:
                    done += 1
                    log.info("Shopify order %s marked as paid", row["order_name"])
                    conn.execute(
                        "UPDATE shopify_orders SET attempts = ?, marked_paid_at = ?, "
                        "next_attempt_at = NULL, last_error = '' WHERE order_id = ?",
                        (attempts, now, row["order_id"]))
        return done

    return mark_paid_orders
