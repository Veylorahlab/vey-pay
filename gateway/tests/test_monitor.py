import asyncio
import json

import httpx

from veypay import invoices, monitor, security, webhooks


def make_invoice(app, key_id=None, amount=1000, **extra):
    state = app.state
    return asyncio.run(invoices.create_invoice(
        state.db, state.wallet, state.settings, api_key_id=key_id,
        amount={"amount_atomic": amount}, **extra))


def poll(app, now=None):
    return asyncio.run(monitor.poll_once(app.state.db, app.state.wallet, app.state.settings, now))


def status(app, invoice_id):
    return invoices.get_invoice(app.state.db, invoice_id)["status"]


def events(app, invoice_id):
    with app.state.db.read() as conn:
        return [json.loads(r["payload"]) for r in conn.execute(
            "SELECT payload FROM webhook_deliveries WHERE invoice_id = ? ORDER BY rowid",
            (invoice_id,))]


def test_full_payment_lifecycle(app, wallet, key):
    inv = make_invoice(app, key_id=1)
    assert poll(app) == 0 and status(app, inv["id"]) == "pending"

    wallet.pay(inv["address_index"], 1000)
    assert poll(app) == 1 and status(app, inv["id"]) == "seen"

    wallet.mine("tx1", blocks=2)
    poll(app)
    assert status(app, inv["id"]) == "seen"

    wallet.height += 1
    poll(app)
    row = invoices.get_invoice(app.state.db, inv["id"])
    assert row["status"] == "confirmed" and row["confirmed_at"] and not row["finalized_at"]

    wallet.height += 2
    poll(app)
    assert invoices.get_invoice(app.state.db, inv["id"])["finalized_at"]
    assert [e["type"] for e in events(app, inv["id"])] == ["invoice.seen", "invoice.confirmed"]
    assert events(app, inv["id"])[1]["data"]["paid"] is True


def test_reorg_reverts_a_confirmed_invoice(app, wallet, key):
    inv = make_invoice(app, key_id=1)
    wallet.pay(inv["address_index"], 1000)
    wallet.mine("tx1", blocks=3)
    poll(app)
    assert status(app, inv["id"]) == "confirmed"

    # The block holding the payment is reorganised away; the transaction is gone.
    wallet.transfers.clear()
    poll(app)
    row = invoices.get_invoice(app.state.db, inv["id"])
    assert row["status"] == "pending" and row["confirmed_at"] is None
    assert row["received_atomic"] == 0
    assert invoices.get_payments(app.state.db, inv["id"]) == []
    last = events(app, inv["id"])[-1]
    assert last["type"] == "invoice.pending" and last["previous_status"] == "confirmed"


def test_partial_payments_add_up(app, wallet):
    inv = make_invoice(app)
    wallet.pay(inv["address_index"], 400, txid="a")
    poll(app)
    assert status(app, inv["id"]) == "underpaid"
    wallet.pay(inv["address_index"], 600, txid="b")
    poll(app)
    assert status(app, inv["id"]) == "seen"
    wallet.mine("a", blocks=1)
    wallet.mine("b", blocks=3)
    poll(app)
    assert status(app, inv["id"]) == "confirmed"


def test_overpayment(app, wallet):
    inv = make_invoice(app)
    wallet.pay(inv["address_index"], 1200)
    wallet.mine("tx1", blocks=3)
    poll(app)
    assert status(app, inv["id"]) == "overpaid"


def test_expiry_and_late_payment(app, wallet, now):
    inv = make_invoice(app, expires_in=300)
    poll(app, now + 301)
    assert status(app, inv["id"]) == "expired"
    wallet.pay(inv["address_index"], 1000)
    wallet.mine("tx1", blocks=3)
    poll(app, now + 400)
    row = invoices.get_invoice(app.state.db, inv["id"])
    assert row["status"] == "confirmed" and row["paid_after_expiry"] == 1


def test_expired_invoice_is_dropped_after_the_late_window(app, wallet, now):
    inv = make_invoice(app, expires_in=300)
    poll(app, now + 301 + 24 * 3600)
    assert invoices.get_invoice(app.state.db, inv["id"])["finalized_at"]
    wallet.pay(inv["address_index"], 1000)
    assert poll(app, now + 400 + 24 * 3600) == 0
    assert status(app, inv["id"]) == "expired"


def test_double_spends_and_locked_outputs_are_not_counted(app, wallet):
    inv = make_invoice(app)
    wallet.pay(inv["address_index"], 1000, txid="ds", double_spend=True)
    poll(app)
    assert status(app, inv["id"]) == "pending"
    wallet.transfers.clear()
    wallet.pay(inv["address_index"], 1000, txid="locked", height=wallet.height - 5,
               unlock_time=999_999)
    poll(app)
    assert status(app, inv["id"]) == "pending"
    payments = invoices.get_payments(app.state.db, inv["id"])
    assert len(payments) == 1 and payments[0]["countable"] == 0


def test_payments_only_count_for_their_own_invoice(app, wallet):
    first, second = make_invoice(app), make_invoice(app)
    wallet.pay(second["address_index"], 1000)
    poll(app)
    assert status(app, first["id"]) == "pending" and status(app, second["id"]) == "seen"


def test_webhook_delivery_signs_and_retries(app, wallet, key, settings):
    inv = make_invoice(app, key_id=1)
    wallet.pay(inv["address_index"], 1000)
    poll(app)
    received, fail = [], [True]

    def handler(request: httpx.Request) -> httpx.Response:
        if fail[0]:
            return httpx.Response(500)
        received.append(request)
        return httpx.Response(200)

    transport = httpx.MockTransport(handler)
    db = app.state.db
    assert asyncio.run(webhooks.deliver_due(db, settings, transport=transport)) == 0
    with db.read() as conn:
        row = conn.execute("SELECT * FROM webhook_deliveries").fetchone()
    assert row["attempts"] == 1 and row["last_error"] == "HTTP 500" and row["next_attempt_at"]
    # Not due yet, so nothing is sent.
    assert asyncio.run(webhooks.deliver_due(db, settings, transport=transport)) == 0

    fail[0] = False
    later = row["next_attempt_at"] + 1
    assert asyncio.run(webhooks.deliver_due(db, settings, now=later, transport=transport)) == 1
    request = received[0]
    assert str(request.url) == "https://shop.example.test/hook"
    assert security.verify_webhook(key["webhook_secret"], request.content,
                                   request.headers["X-VeyPay-Signature"])
    body = json.loads(request.content)
    assert body["type"] == "invoice.seen" and body["id"] == request.headers["X-VeyPay-Event-Id"]
    assert body["data"]["id"] == inv["id"]


def test_webhook_gives_up_after_max_attempts(app, wallet, key, settings):
    inv = make_invoice(app, key_id=1)
    wallet.pay(inv["address_index"], 1000)
    poll(app)
    transport = httpx.MockTransport(lambda request: httpx.Response(503))
    db, when = app.state.db, 0
    for _ in range(settings.webhook_max_attempts):
        when += 10**6
        asyncio.run(webhooks.deliver_due(db, settings, now=when + 2 * 10**9, transport=transport))
    with db.read() as conn:
        row = conn.execute("SELECT * FROM webhook_deliveries").fetchone()
    assert row["attempts"] == settings.webhook_max_attempts and row["next_attempt_at"] is None


def test_retry_delay_grows_and_is_capped():
    assert webhooks.retry_delay(1) == 30
    assert webhooks.retry_delay(2) == 60
    assert webhooks.retry_delay(40) == 6 * 3600


def test_wallet_outage_is_survivable(app, wallet):
    import pytest

    from veypay.wallet import WalletError

    inv = make_invoice(app)
    wallet.fail = True
    with pytest.raises(WalletError):
        poll(app)
    wallet.fail = False
    wallet.pay(inv["address_index"], 1000)
    poll(app)
    assert status(app, inv["id"]) == "seen"
