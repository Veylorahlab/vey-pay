from veypay import invoices
from veypay.pages import add_api_key


def test_health_needs_no_key(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_api_requires_a_valid_key(client, auth):
    assert client.get("/api/v1/invoices").status_code == 401
    bad = client.get("/api/v1/invoices", headers={"Authorization": "Bearer vp_nope"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/v1/invoices", headers=auth).status_code == 200


def test_revoked_key_is_refused(client, app, auth):
    with app.state.db.tx() as conn:
        conn.execute("UPDATE api_keys SET revoked_at = 1")
    assert client.get("/api/v1/invoices", headers=auth).status_code == 401


def test_create_invoice_in_vey(client, auth):
    response = client.post("/api/v1/invoices", headers=auth, json={
        "amount_vey": "2.5", "description": "Order 7", "external_id": "7",
        "metadata": {"order_key": "abc"}, "success_url": "https://shop.example.test/thanks"})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending" and body["paid"] is False
    assert body["amount_atomic"] == "2500000000000" and body["amount_vey"] == "2.5"
    assert body["uri"].startswith("veylorah:Vaddr00001?tx_amount=2.5")
    assert body["payment_url"] == f"https://pay.example.test/pay/{body['id']}"
    assert body["confirmations_required"] == 3
    assert len(body["id"]) >= 20

    fetched = client.get(f"/api/v1/invoices/{body['id']}", headers=auth).json()
    assert fetched == body


def test_create_invoice_in_fiat_uses_the_merchants_rate(client, app, auth):
    missing = client.post("/api/v1/invoices", headers=auth,
                          json={"fiat_amount": "10.00", "currency": "GBP"})
    assert missing.status_code == 422 and "no exchange rate" in missing.json()["error"]["message"]
    invoices.set_rate(app.state.db, "gbp", "0.25")
    body = client.post("/api/v1/invoices", headers=auth,
                       json={"fiat_amount": "10.00", "currency": "GBP"}).json()
    assert body["amount_vey"] == "40" and body["rate"] == "0.25"
    assert body["fiat_amount"] == "10.00" and body["fiat_currency"] == "GBP"
    assert client.get("/api/v1/rates", headers=auth).json() == {"rates": {"GBP": "0.25"}}


def test_invalid_invoices_are_rejected(client, auth):
    cases = [
        {},
        {"amount_vey": "1", "amount_atomic": 5},
        {"amount_vey": "-1"},
        {"amount_vey": "abc"},
        {"amount_vey": 1.5},
        {"amount_atomic": 0},
        {"amount_vey": "1", "expires_in": 10},
        {"amount_vey": "1", "confirmations": 0},
        {"amount_vey": "1", "success_url": "javascript:alert(1)"},
        {"amount_vey": "1", "webhook_url": "http://plain.example.test/hook"},
        {"amount_vey": "1", "metadata": {"x": "y" * 5000}},
        {"amount_vey": "1", "description": "d" * 201},
        {"amount_vey": "1", "unknown_field": True},
    ]
    for case in cases:
        response = client.post("/api/v1/invoices", headers=auth, json=case)
        assert response.status_code == 422, case
        assert response.json()["error"]["code"] == "invalid_request"


def test_idempotency_key_returns_the_same_invoice(client, auth, wallet):
    headers = {**auth, "Idempotency-Key": "order-9"}
    first = client.post("/api/v1/invoices", headers=headers, json={"amount_vey": "1"}).json()
    again = client.post("/api/v1/invoices", headers=headers, json={"amount_vey": "1"}).json()
    assert first["id"] == again["id"]
    assert wallet.next_index == 2


def test_keys_cannot_see_each_others_invoices(client, app, auth):
    mine = client.post("/api/v1/invoices", headers=auth, json={"amount_vey": "1"}).json()
    other = add_api_key(app.state.db, "other", "", False)
    theirs = {"Authorization": f"Bearer {other['api_key']}"}
    assert client.get(f"/api/v1/invoices/{mine['id']}", headers=theirs).status_code == 404
    assert client.get("/api/v1/invoices", headers=theirs).json()["invoices"] == []
    assert client.post(f"/api/v1/invoices/{mine['id']}/cancel",
                       headers=theirs).status_code == 404


def test_list_filters_and_paging(client, auth):
    for n in range(3):
        client.post("/api/v1/invoices", headers=auth,
                    json={"amount_vey": "1", "external_id": f"o{n}"})
    assert len(client.get("/api/v1/invoices?limit=2", headers=auth).json()["invoices"]) == 2
    found = client.get("/api/v1/invoices?external_id=o1", headers=auth).json()["invoices"]
    assert [i["external_id"] for i in found] == ["o1"]
    assert client.get("/api/v1/invoices?status=bogus", headers=auth).status_code == 422


def test_cancel_expires_a_pending_invoice(client, app, auth):
    import asyncio

    from veypay import monitor

    inv = client.post("/api/v1/invoices", headers=auth, json={"amount_vey": "1"}).json()
    assert client.post(f"/api/v1/invoices/{inv['id']}/cancel", headers=auth).status_code == 200
    asyncio.run(monitor.poll_once(app.state.db, app.state.wallet, app.state.settings))
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=auth).json()["status"] == "expired"
    assert client.post(f"/api/v1/invoices/{inv['id']}/cancel", headers=auth).status_code == 409


def test_wallet_outage_gives_503(client, auth, wallet):
    wallet.fail = True
    response = client.post("/api/v1/invoices", headers=auth, json={"amount_vey": "1"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "wallet_unavailable"


def test_rate_limit_on_failed_auth(client):
    codes = [client.get("/api/v1/invoices", headers={"Authorization": "Bearer x"}).status_code
             for _ in range(22)]
    assert codes[0] == 401 and codes[-1] == 429


def test_oversized_body_is_refused(client, auth):
    response = client.post("/api/v1/invoices", headers=auth, content=b"x" * (300 * 1024))
    assert response.status_code == 413


def test_payment_links(client, auth, app):
    made = client.post("/api/v1/payment-links", headers=auth,
                       json={"title": "Donation", "amount_vey": "5"})
    assert made.status_code == 201
    link = made.json()
    assert link["url"] == f"https://pay.example.test/l/{link['id']}"
    assert "Donation" in client.get(f"/l/{link['id']}").text

    started = client.post(f"/l/{link['id']}", follow_redirects=False)
    assert started.status_code == 303 and started.headers["location"].startswith("/pay/")
    invoice_id = started.headers["location"].rsplit("/", 1)[1]
    invoice = client.get(f"/api/v1/invoices/{invoice_id}", headers=auth).json()
    assert invoice["amount_vey"] == "5" and invoice["external_id"] == f"link:{link['id']}"

    assert client.delete(f"/api/v1/payment-links/{link['id']}", headers=auth).status_code == 200
    assert client.get(f"/l/{link['id']}").status_code == 404
    assert client.post(f"/l/{link['id']}").status_code == 404
    bad = client.post("/api/v1/payment-links", headers=auth, json={"title": "x"})
    assert bad.status_code == 422


def test_status_reports_view_only(client, auth, wallet):
    assert client.get("/api/v1/status", headers=auth).json()["view_only"] is True
