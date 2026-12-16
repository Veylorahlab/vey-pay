import asyncio
import base64
import hashlib
import hmac
import json

import httpx

from veypay import invoices, monitor, shopify

SECRET = "client-secret"
SHOP = "demo-shop.myshopify.com"


def signed(client, order, topic="orders/create", secret=SECRET, shop=SHOP):
    body = json.dumps(order).encode()
    mac = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    return client.post("/integrations/shopify/webhooks", content=body, headers={
        "X-Shopify-Hmac-Sha256": mac, "X-Shopify-Topic": topic,
        "X-Shopify-Shop-Domain": shop, "Content-Type": "application/json"})


ORDER = {
    "id": 5551234567890, "name": "#1001", "confirmation_number": "XK4TR9Q2M",
    "currency": "GBP", "total_price": "20.00", "total_outstanding": "20.00",
    "financial_status": "pending", "payment_gateway_names": ["Pay with VEY"],
}


def test_helpers():
    assert shopify.order_number("gid://shopify/Order/123") == 123
    assert shopify.order_number("gid://shopify/OrderIdentity/123") == 123
    assert shopify.order_number("123") == 123
    assert shopify.order_number("../../etc") is None
    assert shopify.wants_vey({"payment_gateway_names": ["pay with vey "]}, "Pay with VEY")
    assert not shopify.wants_vey({"payment_gateway_names": ["shopify_payments"]}, "Pay with VEY")


def test_webhook_signature_and_shop_are_checked(client, app):
    assert signed(client, ORDER, secret="wrong").status_code == 401
    assert signed(client, ORDER, shop="other.myshopify.com").status_code == 401
    with app.state.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shopify_orders").fetchone()[0] == 0


def test_other_topics_and_payment_methods_are_ignored(client, app):
    assert signed(client, ORDER, topic="orders/paid").json() == {"ignored": "topic"}
    card = {**ORDER, "payment_gateway_names": ["shopify_payments"]}
    assert signed(client, card).json() == {"ignored": "payment method"}
    with app.state.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0


def test_order_becomes_an_invoice_once(client, app, wallet):
    invoices.set_rate(app.state.db, "GBP", "0.5")
    assert signed(client, ORDER).json() == {"invoice": "created"}
    assert signed(client, ORDER).json() == {"invoice": "exists"}
    with app.state.db.read() as conn:
        rows = conn.execute("SELECT * FROM invoices").fetchall()
    assert len(rows) == 1 and rows[0]["source"] == "shopify"
    assert rows[0]["amount_atomic"] == 40 * 10**12
    assert rows[0]["external_id"] == "shopify:5551234567890"


def test_missing_rate_is_recorded_not_retried(client, app):
    assert signed(client, ORDER).json() == {"invoice": "not created"}
    with app.state.db.read() as conn:
        row = conn.execute("SELECT * FROM shopify_orders").fetchone()
    assert row["invoice_id"] is None and "no exchange rate" in row["last_error"]
    page = client.get("/integrations/shopify/pay?order=5551234567890&key=XK4TR9Q2M")
    assert page.status_code == 503


def test_wallet_outage_asks_shopify_to_retry(client, app, wallet):
    invoices.set_rate(app.state.db, "GBP", "0.5")
    wallet.fail = True
    assert signed(client, ORDER).status_code == 503
    wallet.fail = False
    assert signed(client, ORDER).json() == {"invoice": "created"}


def test_pay_link_needs_the_confirmation_number(client, app):
    invoices.set_rate(app.state.db, "GBP", "0.5")
    signed(client, ORDER)
    good = client.get("/integrations/shopify/pay?order=gid://shopify/Order/5551234567890"
                      "&key=XK4TR9Q2M", follow_redirects=False)
    assert good.status_code == 303 and good.headers["location"].startswith("/pay/")
    for query in ("order=5551234567890&key=WRONG", "order=5551234567890", "order=1&key=x",
                  "order=abc&key=XK4TR9Q2M"):
        response = client.get(f"/integrations/shopify/pay?{query}", follow_redirects=False)
        assert response.status_code == 200 and "location" not in response.headers
        assert "Preparing your payment" in response.text


def fake_shopify(calls, user_errors=None, status="PENDING"):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/admin/oauth/access_token":
            assert b"grant_type=client_credentials" in request.content
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 86399})
        assert request.headers["X-Shopify-Access-Token"] == "tok"
        assert request.url.host == SHOP and "/admin/api/2026-10/graphql.json" in request.url.path
        body = json.loads(request.content)
        if "orderMarkAsPaid" in body["query"]:
            assert body["variables"]["input"]["id"] == "gid://shopify/Order/5551234567890"
            return httpx.Response(200, json={"data": {"orderMarkAsPaid": {
                "userErrors": user_errors or [], "order": {"id": "x"}}}})
        return httpx.Response(200, json={"data": {"order": {
            "id": "x", "displayFinancialStatus": status}}})
    return httpx.MockTransport(handler)


def pay_and_confirm(client, app, wallet):
    invoices.set_rate(app.state.db, "GBP", "0.5")
    signed(client, ORDER)
    wallet.pay(1, 40 * 10**12)
    wallet.mine("tx1", blocks=3)
    asyncio.run(monitor.poll_once(app.state.db, wallet, app.state.settings))


def run_task(app, transport, now=None):
    task = shopify.make_task(shopify.AdminClient(app.state.settings, transport=transport))
    return asyncio.run(task(app.state.db, app.state.settings, now))


def test_confirmed_invoice_marks_the_order_paid(client, app, wallet):
    calls = []
    transport = fake_shopify(calls)
    signed_before = run_task(app, transport)
    assert signed_before == 0 and calls == []
    pay_and_confirm(client, app, wallet)
    assert run_task(app, transport) == 1
    assert [c.url.path for c in calls] == ["/admin/oauth/access_token",
                                           "/admin/api/2026-10/graphql.json"]
    with app.state.db.read() as conn:
        assert conn.execute("SELECT marked_paid_at FROM shopify_orders").fetchone()[0]
    assert run_task(app, transport) == 0


def test_unpaid_invoice_never_marks_the_order_paid(client, app, wallet):
    invoices.set_rate(app.state.db, "GBP", "0.5")
    signed(client, ORDER)
    wallet.pay(1, 40 * 10**12)  # seen, not confirmed
    asyncio.run(monitor.poll_once(app.state.db, wallet, app.state.settings))
    calls = []
    assert run_task(app, fake_shopify(calls)) == 0 and calls == []


def test_mark_paid_errors_are_retried_with_backoff(client, app, wallet, now):
    pay_and_confirm(client, app, wallet)
    errors = [{"field": ["id"], "message": "Order cannot be marked as paid."}]
    assert run_task(app, fake_shopify([], user_errors=errors), now) == 0
    with app.state.db.read() as conn:
        row = conn.execute("SELECT * FROM shopify_orders").fetchone()
    assert row["attempts"] == 1 and "cannot be marked" in row["last_error"]
    assert row["next_attempt_at"] > now
    assert run_task(app, fake_shopify([]), now) == 0  # not due yet
    assert run_task(app, fake_shopify([]), row["next_attempt_at"] + 1) == 1


def test_order_already_paid_by_hand_counts_as_done(client, app, wallet):
    pay_and_confirm(client, app, wallet)
    errors = [{"field": ["id"], "message": "Order cannot be marked as paid."}]
    assert run_task(app, fake_shopify([], user_errors=errors, status="PAID")) == 1


def test_integration_is_off_without_credentials(settings, wallet):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from veypay.app import create_app

    app = create_app(replace(settings, shopify_client_secret=""), wallet=wallet)
    with TestClient(app) as plain:
        assert signed(plain, ORDER).status_code == 404
        assert plain.get("/integrations/shopify/pay?order=1&key=x").status_code == 404
