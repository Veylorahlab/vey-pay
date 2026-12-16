"""Hosted payment page, payment links and the admin pages."""

from __future__ import annotations

import hmac
import secrets
import time
from pathlib import Path

import segno
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from . import invoices, money, security, webhooks
from .api import client_ip, create_link, link_view
from .wallet import WalletError

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters["vey"] = money.format_vey
templates.env.filters["ts"] = lambda value: (
    time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(value)) if value else "")

SESSION_COOKIE = "vp_session"
PRE_COOKIE = "vp_pre"
PAGE_SIZE = 50


def _limited(request: Request, bucket: str, limit: int | None = None) -> bool:
    state = request.app.state
    return not state.limiter.allow(bucket, client_ip(request),
                                   limit or state.settings.rate_limit_public)


def _message(request: Request, title: str, text: str, status: int = 200, refresh: int = 0):
    return templates.TemplateResponse(request, "message.html", {
        "title": title, "text": text, "refresh": refresh,
        "merchant": request.app.state.settings.merchant_name}, status_code=status)


def _qr_svg(data: str) -> Markup:
    qr = segno.make(data, error="m")
    return Markup(qr.svg_inline(scale=5, border=2, dark="#111111", light="#ffffff"))  # noqa: S704


# --- Payment page -----------------------------------------------------------

@router.get("/pay/{invoice_id}", response_class=HTMLResponse)
async def pay_page(request: Request, invoice_id: str):
    state = request.app.state
    if _limited(request, "public"):
        return _message(request, "Slow down", "Too many requests. Try again in a minute.", 429)
    row = invoices.get_invoice(state.db, invoice_id)
    if row is None:
        return _message(request, "Not found", "This payment page does not exist.", 404)
    view = invoices.public_view(state.settings, row, invoices.get_payments(state.db, invoice_id))
    return templates.TemplateResponse(request, "pay.html", {
        "inv": view, "qr": _qr_svg(view["uri"]), "now": int(time.time()),
        "merchant": state.settings.merchant_name})


@router.get("/pay/{invoice_id}/status")
async def pay_status(request: Request, invoice_id: str):
    state = request.app.state
    if _limited(request, "public"):
        return JSONResponse({"error": {"code": "rate_limited", "message": "slow down"}}, 429)
    row = invoices.get_invoice(state.db, invoice_id)
    if row is None:
        return JSONResponse({"error": {"code": "not_found", "message": "no such invoice"}}, 404)
    view = invoices.public_view(state.settings, row, invoices.get_payments(state.db, invoice_id))
    return JSONResponse(view, headers={"Cache-Control": "no-store"})


# --- Payment links ----------------------------------------------------------

def _get_link(request: Request, link_id: str):
    with request.app.state.db.read() as conn:
        return conn.execute("SELECT * FROM payment_links WHERE id = ? AND active = 1",
                            (link_id,)).fetchone()


@router.get("/l/{link_id}", response_class=HTMLResponse)
async def link_page(request: Request, link_id: str):
    if _limited(request, "public"):
        return _message(request, "Slow down", "Too many requests. Try again in a minute.", 429)
    row = _get_link(request, link_id)
    if row is None:
        return _message(request, "Not found", "This payment link is not active.", 404)
    state = request.app.state
    return templates.TemplateResponse(request, "link.html", {
        "link": link_view(state.settings, row), "merchant": state.settings.merchant_name})


@router.post("/l/{link_id}")
async def link_start(request: Request, link_id: str):
    """Create a fresh invoice for this link and send the payer to its page."""
    state = request.app.state
    if _limited(request, "link-create", 10):
        return _message(request, "Slow down", "Too many requests. Try again in a minute.", 429)
    row = _get_link(request, link_id)
    if row is None:
        return _message(request, "Not found", "This payment link is not active.", 404)
    try:
        if row["amount_atomic"]:
            amount = {"amount_atomic": row["amount_atomic"]}
        else:
            amount = invoices.resolve_amount(state.db, fiat_amount=row["fiat_amount"],
                                             currency=row["fiat_currency"])
        invoice = await invoices.create_invoice(
            state.db, state.wallet, state.settings, api_key_id=row["api_key_id"],
            source="link", amount=amount, description=row["title"],
            external_id=f"link:{row['id']}", success_url=row["success_url"])
    except invoices.InvoiceError:
        return _message(request, "Unavailable",
                        "This payment link is not set up correctly. Contact the seller.", 503)
    except WalletError:
        return _message(request, "Unavailable",
                        "Payments are temporarily unavailable. Try again shortly.", 503)
    return RedirectResponse(f"/pay/{invoice['id']}", status_code=303)


# --- Admin ------------------------------------------------------------------

def _admin_user(request: Request) -> str | None:
    cookie = request.cookies.get(SESSION_COOKIE, "")
    return security.read_session(request.app.state.settings.secret_key, cookie) if cookie else None


def _guard(request: Request, csrf: str | None = None):
    """Return a response to send instead of the page, or None when access is fine."""
    settings = request.app.state.settings
    if not settings.admin_password_hash:
        return _message(request, "Admin disabled",
                        "Set VEYPAY_ADMIN_PASSWORD_HASH to enable the admin pages.", 404)
    if _admin_user(request) is None:
        return RedirectResponse("/admin/login", status_code=303)
    if csrf is not None and not security.check_csrf(
            settings.secret_key, request.cookies.get(SESSION_COOKIE, ""), csrf):
        return _message(request, "Request refused", "The form expired. Go back and retry.", 403)
    return None


def _admin_page(request: Request, name: str, **context):
    settings = request.app.state.settings
    context.update(
        csrf=security.csrf_token(settings.secret_key, request.cookies.get(SESSION_COOKIE, "")),
        merchant=settings.merchant_name, shopify=settings.shopify_enabled)
    response = templates.TemplateResponse(request, name, context)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/admin/login", response_class=HTMLResponse)
async def login_form(request: Request):
    settings = request.app.state.settings
    if not settings.admin_password_hash:
        return _guard(request)
    pre = request.cookies.get(PRE_COOKIE) or secrets.token_urlsafe(16)
    response = templates.TemplateResponse(request, "admin_login.html", {
        "csrf": security.csrf_token(settings.secret_key, pre), "error": "",
        "merchant": settings.merchant_name})
    response.set_cookie(PRE_COOKIE, pre, httponly=True, samesite="strict",
                        secure=settings.secure_cookies, max_age=3600, path="/admin")
    return response


@router.post("/admin/login")
async def login(request: Request, username: str = Form(""), password: str = Form(""),
                csrf: str = Form("")):
    settings = request.app.state.settings
    if not settings.admin_password_hash:
        return _guard(request)
    if _limited(request, "login", 5):
        return _message(request, "Slow down", "Too many sign-in attempts. Wait a minute.", 429)
    pre = request.cookies.get(PRE_COOKIE, "")
    if not pre or not security.check_csrf(settings.secret_key, pre, csrf):
        return _message(request, "Request refused", "The form expired. Go back and retry.", 403)
    user_ok = hmac.compare_digest(username.encode(), settings.admin_user.encode())
    password_ok = security.verify_password(password, settings.admin_password_hash)
    if not (user_ok and password_ok):
        return templates.TemplateResponse(request, "admin_login.html", {
            "csrf": csrf, "error": "Wrong user name or password.",
            "merchant": settings.merchant_name}, status_code=401)
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(SESSION_COOKIE, security.make_session(settings.secret_key, username),
                        httponly=True, samesite="strict", secure=settings.secure_cookies,
                        max_age=security.SESSION_LIFETIME, path="/")
    response.delete_cookie(PRE_COOKIE, path="/admin")
    return response


@router.post("/admin/logout")
async def logout(request: Request, csrf: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/admin", response_class=HTMLResponse)
async def admin_invoices(request: Request, status: str = "", page: int = 1):
    if (blocked := _guard(request)) is not None:
        return blocked
    page = max(page, 1)
    sql, args = "SELECT * FROM invoices", []
    if status in invoices.STATUSES:
        sql, args = sql + " WHERE status = ?", [status]
    sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    with request.app.state.db.read() as conn:
        rows = conn.execute(sql, [*args, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE]).fetchall()
        counts = dict(conn.execute(
            "SELECT status, COUNT(*) FROM invoices GROUP BY status").fetchall())
    return _admin_page(request, "admin_invoices.html", rows=rows[:PAGE_SIZE], status=status,
                       page=page, more=len(rows) > PAGE_SIZE, counts=counts,
                       statuses=invoices.STATUSES)


@router.get("/admin/invoices/{invoice_id}", response_class=HTMLResponse)
async def admin_invoice(request: Request, invoice_id: str):
    if (blocked := _guard(request)) is not None:
        return blocked
    state = request.app.state
    row = invoices.get_invoice(state.db, invoice_id)
    if row is None:
        return _message(request, "Not found", "No such invoice.", 404)
    with state.db.read() as conn:
        deliveries = conn.execute(
            "SELECT * FROM webhook_deliveries WHERE invoice_id = ? ORDER BY created_at",
            (invoice_id,)).fetchall()
    return _admin_page(request, "admin_invoice.html", inv=row, deliveries=deliveries,
                       payments=invoices.get_payments(state.db, invoice_id),
                       pay_url=invoices.payment_url(state.settings, invoice_id))


@router.post("/admin/webhooks/{delivery_id}/retry")
async def admin_retry(request: Request, delivery_id: str, csrf: str = Form(""),
                      invoice_id: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    webhooks.retry_now(request.app.state.db, delivery_id)
    return RedirectResponse(f"/admin/invoices/{invoice_id}", status_code=303)


@router.get("/admin/keys", response_class=HTMLResponse)
async def admin_keys(request: Request):
    if (blocked := _guard(request)) is not None:
        return blocked
    with request.app.state.db.read() as conn:
        rows = conn.execute("SELECT * FROM api_keys ORDER BY created_at DESC").fetchall()
    return _admin_page(request, "admin_keys.html", rows=rows, created=None, error="")


def add_api_key(db, name: str, webhook_url: str, allow_http: bool) -> dict:
    name = invoices._clean_text(name, "name", 60) or "API key"
    webhook_url = security.check_url(webhook_url, "webhook URL", allow_http=allow_http)
    key, prefix, key_hash = security.new_api_key()
    secret = security.new_webhook_secret()
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO api_keys(name, prefix, key_hash, webhook_url, webhook_secret, "
            "created_at) VALUES (?,?,?,?,?,?)",
            (name, prefix, key_hash, webhook_url, secret, int(time.time())))
    return {"name": name, "api_key": key, "webhook_secret": secret, "webhook_url": webhook_url}


@router.post("/admin/keys", response_class=HTMLResponse)
async def admin_keys_create(request: Request, csrf: str = Form(""), name: str = Form(""),
                            webhook_url: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    state = request.app.state
    created, error = None, ""
    try:
        created = add_api_key(state.db, name, webhook_url, state.settings.webhook_allow_http)
    except (ValueError, invoices.InvoiceError) as exc:
        error = str(exc)
    with state.db.read() as conn:
        rows = conn.execute("SELECT * FROM api_keys ORDER BY created_at DESC").fetchall()
    return _admin_page(request, "admin_keys.html", rows=rows, created=created, error=error)


@router.post("/admin/keys/{key_id}/revoke")
async def admin_keys_revoke(request: Request, key_id: int, csrf: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    with request.app.state.db.tx() as conn:
        conn.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                     (int(time.time()), key_id))
    return RedirectResponse("/admin/keys", status_code=303)


@router.get("/admin/rates", response_class=HTMLResponse)
async def admin_rates(request: Request):
    if (blocked := _guard(request)) is not None:
        return blocked
    return _admin_page(request, "admin_rates.html",
                       rates=invoices.get_rates(request.app.state.db), error="")


@router.post("/admin/rates", response_class=HTMLResponse)
async def admin_rates_set(request: Request, csrf: str = Form(""), currency: str = Form(""),
                          rate: str = Form(""), remove: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    db, error = request.app.state.db, ""
    try:
        invoices.set_rate(db, currency, None if remove else rate)
    except money.AmountError as exc:
        error = str(exc)
    return _admin_page(request, "admin_rates.html", rates=invoices.get_rates(db), error=error)


def _links(request: Request):
    state = request.app.state
    with state.db.read() as conn:
        rows = conn.execute("SELECT * FROM payment_links ORDER BY created_at DESC").fetchall()
    return [link_view(state.settings, row) for row in rows]


@router.get("/admin/links", response_class=HTMLResponse)
async def admin_links(request: Request):
    if (blocked := _guard(request)) is not None:
        return blocked
    return _admin_page(request, "admin_links.html", links=_links(request), error="")


@router.post("/admin/links", response_class=HTMLResponse)
async def admin_links_create(request: Request, csrf: str = Form(""), title: str = Form(""),
                             amount: str = Form(""), currency: str = Form("VEY"),
                             success_url: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    error = ""
    try:
        code = money.normalise_currency(currency or "VEY")
        if code == "VEY":
            create_link(request.app.state.db, api_key_id=None, title=title, amount_vey=amount,
                        success_url=success_url)
        else:
            create_link(request.app.state.db, api_key_id=None, title=title, fiat_amount=amount,
                        currency=code, success_url=success_url)
    except (invoices.InvoiceError, money.AmountError) as exc:
        error = str(exc)
    return _admin_page(request, "admin_links.html", links=_links(request), error=error)


@router.post("/admin/links/{link_id}/disable")
async def admin_links_disable(request: Request, link_id: str, csrf: str = Form("")):
    if (blocked := _guard(request, csrf)) is not None:
        return blocked
    with request.app.state.db.tx() as conn:
        conn.execute("UPDATE payment_links SET active = 0 WHERE id = ?", (link_id,))
    return RedirectResponse("/admin/links", status_code=303)
