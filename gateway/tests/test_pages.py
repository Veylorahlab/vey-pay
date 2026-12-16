import asyncio
import re

from conftest import ADMIN_PASSWORD

from veypay import monitor
from veypay.app import StartupError, prepare_wallet


def new_invoice(client, auth, **extra):
    return client.post("/api/v1/invoices", headers=auth,
                       json={"amount_vey": "1.25", **extra}).json()


def test_payment_page_shows_amount_address_and_qr(client, auth):
    inv = new_invoice(client, auth, description="Order <b>7</b>")
    page = client.get(f"/pay/{inv['id']}")
    assert page.status_code == 200
    assert "Send 1.25 VEY" in page.text and inv["address"] in page.text
    assert "<svg" in page.text and 'href="veylorah:' in page.text
    # Merchant text is escaped.
    assert "Order &lt;b&gt;7&lt;/b&gt;" in page.text and "<b>7</b>" not in page.text


def test_security_headers(client, auth):
    inv = new_invoice(client, auth)
    headers = client.get(f"/pay/{inv['id']}").headers
    csp = headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" in headers


def test_public_status_hides_private_fields(client, auth, app, wallet):
    inv = new_invoice(client, auth, metadata={"secret": "s"}, external_id="order-1")
    public = client.get(f"/pay/{inv['id']}/status").json()
    assert public["status"] == "pending"
    for private in ("metadata", "external_id", "payments", "payment_url"):
        assert private not in public
    assert client.get("/pay/does-not-exist/status").status_code == 404
    assert client.get("/pay/does-not-exist").status_code == 404

    wallet.pay(1, 1_250_000_000_000)
    wallet.mine("tx1", blocks=3)
    asyncio.run(monitor.poll_once(app.state.db, wallet, app.state.settings))
    assert "Payment complete" in client.get(f"/pay/{inv['id']}").text


def login(client):
    form = client.get("/admin/login")
    token = re.search(r'name="csrf" value="([^"]+)"', form.text).group(1)
    return client.post("/admin/login", data={"username": "admin", "password": ADMIN_PASSWORD,
                                             "csrf": token}, follow_redirects=False)


def csrf_of(client, path="/admin/keys"):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(path).text).group(1)


def test_admin_requires_login(client):
    response = client.get("/admin", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/admin/login"
    assert client.get("/admin/keys", follow_redirects=False).status_code == 303


def test_admin_login_and_cookie_flags(client):
    response = login(client)
    assert response.status_code == 303
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
    assert "Invoices" in client.get("/admin").text


def test_admin_login_rejects_wrong_password_and_missing_csrf(client):
    form = client.get("/admin/login")
    token = re.search(r'name="csrf" value="([^"]+)"', form.text).group(1)
    wrong = client.post("/admin/login", data={"username": "admin", "password": "nope",
                                              "csrf": token})
    assert wrong.status_code == 401
    no_csrf = client.post("/admin/login", data={"username": "admin",
                                                "password": ADMIN_PASSWORD})
    assert no_csrf.status_code == 403


def test_admin_posts_need_a_csrf_token(client, app):
    login(client)
    refused = client.post("/admin/keys", data={"name": "x"})
    assert refused.status_code == 403
    with app.state.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM api_keys").fetchone()[0] == 0

    made = client.post("/admin/keys", data={"name": "shop", "csrf": csrf_of(client)})
    assert made.status_code == 200 and "vp_" in made.text and "whsec_" in made.text
    with app.state.db.read() as conn:
        row = conn.execute("SELECT * FROM api_keys").fetchone()
    # Only a hash of the key is stored.
    assert row["key_hash"] not in made.text and "vp_" not in row["key_hash"]


def test_admin_rates_links_and_invoice_pages(client, auth, app):
    login(client)
    token = csrf_of(client)
    assert "0.25" in client.post("/admin/rates", data={
        "currency": "GBP", "rate": "0.25", "csrf": token}).text
    assert "greater than zero" in client.post("/admin/rates", data={
        "currency": "GBP", "rate": "0", "csrf": token}).text
    links = client.post("/admin/links", data={"title": "Tip jar", "amount": "2",
                                              "currency": "VEY", "csrf": token})
    assert "Tip jar" in links.text and "/l/" in links.text
    inv = new_invoice(client, auth)
    assert inv["address"] in client.get(f"/admin/invoices/{inv['id']}").text
    assert "1.25" in client.get("/admin?status=pending").text


def test_admin_logout(client):
    login(client)
    out = client.post("/admin/logout", data={"csrf": csrf_of(client)}, follow_redirects=False)
    assert out.status_code == 303
    assert client.get("/admin", follow_redirects=False).status_code == 303


def test_gateway_refuses_a_wallet_that_can_spend(wallet, settings):
    import pytest

    wallet.view_only = False
    with pytest.raises(StartupError):
        asyncio.run(prepare_wallet(wallet, settings))
    wallet.view_only = True
    asyncio.run(prepare_wallet(wallet, settings))
