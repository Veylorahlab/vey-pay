#!/usr/bin/env python3
"""End-to-end test against real Veylorah binaries on a private test network.

Needs (see scripts/e2e-testnet.sh, which sets all of this up):
  * a node RPC that can mine on demand (offline testnet, fixed difficulty);
  * a wallet RPC holding the merchant's VIEW-ONLY wallet (used by the gateway);
  * a wallet RPC holding a funded payer wallet.

It starts the gateway, a webhook receiver and a stand-in for the Shopify Admin
API, then pays real invoices and checks every state and every signed webhook.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from veypay import security
from veypay.db import Database
from veypay.pages import add_api_key

SHOPIFY_SECRET = "e2e-shopify-client-secret"
SHOPIFY_SHOP = "e2e-shop.myshopify.com"


def log(message: str) -> None:
    print(f"[e2e] {message}", flush=True)


class Receiver:
    """Webhook receiver + stand-in Shopify Admin API on one local port."""

    def __init__(self):
        self.secret = ""
        self.events: list[dict] = []
        self.bad_signatures = 0
        self.replays = 0
        self.seen_ids: set[str] = set()
        self.marked_paid: list[str] = []
        self.fail_first = True
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, status: int, body: dict):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                if self.path == "/hook":
                    if outer.fail_first:
                        # Prove that a failed delivery is retried.
                        outer.fail_first = False
                        return self._reply(500, {})
                    header = self.headers.get("X-VeyPay-Signature", "")
                    if not security.verify_webhook(outer.secret, body, header):
                        outer.bad_signatures += 1
                        return self._reply(400, {})
                    event = json.loads(body)
                    if event["id"] in outer.seen_ids:
                        outer.replays += 1
                    else:
                        outer.seen_ids.add(event["id"])
                        outer.events.append(event)
                    return self._reply(200, {})
                if self.path == "/admin/oauth/access_token":
                    return self._reply(200, {"access_token": "e2e-token", "expires_in": 86399})
                if self.path.startswith("/admin/api/") and self.path.endswith("/graphql.json"):
                    if self.headers.get("X-Shopify-Access-Token") != "e2e-token":
                        return self._reply(401, {})
                    request = json.loads(body)
                    if "orderMarkAsPaid" in request["query"]:
                        outer.marked_paid.append(request["variables"]["input"]["id"])
                        return self._reply(200, {"data": {"orderMarkAsPaid": {
                            "userErrors": [], "order": {"id": "x"}}}})
                return self._reply(404, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def types_for(self, invoice_id: str) -> list[str]:
        return [e["type"] for e in self.events if e["data"]["id"] == invoice_id]


class Chain:
    def __init__(self, node_url: str, payer_url: str, merchant_url: str):
        self.node, self.payer_url, self.merchant_url = node_url, payer_url, merchant_url
        self.http = httpx.Client(timeout=120, trust_env=False)

    def rpc(self, url: str, method: str, params: dict | None = None) -> dict:
        reply = self.http.post(f"{url}/json_rpc", json={
            "jsonrpc": "2.0", "id": "0", "method": method, "params": params or {}}).json()
        if "error" in reply:
            raise RuntimeError(f"{method}: {reply['error']}")
        return reply["result"]

    def height(self) -> int:
        return self.rpc(self.node, "get_info")["height"]

    def mine(self, blocks: int) -> None:
        address = self.rpc(self.payer_url, "get_address", {"account_index": 0})["address"]
        target = self.height() + blocks
        self.http.post(f"{self.node}/start_mining", json={
            "miner_address": address, "threads_count": 1,
            "do_background_mining": False, "ignore_battery": True})
        try:
            deadline = time.time() + 600
            while self.height() < target:
                if time.time() > deadline:
                    raise RuntimeError("mining is too slow")
                time.sleep(0.05)
        finally:
            self.http.post(f"{self.node}/stop_mining", json={})

    def pay(self, address: str, atomic: int) -> str:
        self.rpc(self.payer_url, "refresh")
        result = self.rpc(self.payer_url, "transfer", {
            "destinations": [{"address": address, "amount": atomic}],
            "account_index": 0, "priority": 1})
        return result["tx_hash"]


def wait_for(what: str, check, timeout: float = 120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.5)
    raise AssertionError(f"timed out waiting for {what}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", default="http://127.0.0.1:18081")
    parser.add_argument("--merchant-wallet", default="http://127.0.0.1:18084")
    parser.add_argument("--payer-wallet", default="http://127.0.0.1:18083")
    parser.add_argument("--gateway-port", type=int, default=18090)
    parser.add_argument("--confirmations", type=int, default=10)
    args = parser.parse_args()

    chain = Chain(args.node, args.payer_wallet, args.merchant_wallet)
    fork = chain.rpc(args.node, "hard_fork_info")
    info = chain.rpc(args.node, "get_info")
    log(f"node: {info['nettype']} height {info['height']} hard fork version {fork['version']}")
    assert fork["version"] >= 17, "the chain has not reached the FCMP++ fork yet"

    version = chain.rpc(args.merchant_wallet, "get_version")
    assert version["watch_only"] is True, "merchant wallet must be view-only"
    try:
        chain.rpc(args.merchant_wallet, "query_key", {"key_type": "spend_key"})
    except RuntimeError as exc:
        log(f"view-only wallet has no spend key: {str(exc)[:80]}")
    else:
        raise AssertionError("the merchant wallet gave out a spend key")
    # Asked to pay, a view-only wallet can only prepare an unsigned transaction
    # for signing elsewhere. Nothing may reach the node's pool.
    pool_before = chain.rpc(args.node, "get_info")["tx_pool_size"]
    payer_address = chain.rpc(args.payer_wallet, "get_address", {"account_index": 0})["address"]
    try:
        attempt = chain.rpc(args.merchant_wallet, "transfer", {
            "destinations": [{"address": payer_address, "amount": 1}]})
    except RuntimeError:
        attempt = None
    if attempt is not None:
        assert attempt.get("unsigned_txset") and not attempt.get("tx_blob")
    time.sleep(2)
    assert chain.rpc(args.node, "get_info")["tx_pool_size"] == pool_before
    log("view-only wallet cannot send: nothing reached the pool")

    receiver = Receiver()
    workdir = tempfile.mkdtemp(prefix="veypay-e2e-")
    db_path = os.path.join(workdir, "veypay.sqlite3")
    base = f"http://127.0.0.1:{args.gateway_port}"
    env = {
        **os.environ,
        "VEYPAY_DB_PATH": db_path,
        "VEYPAY_PUBLIC_URL": base,
        "VEYPAY_SECRET_KEY": "e2e-" + "x" * 40,
        "VEYPAY_WALLET_RPC_URL": f"{args.merchant_wallet}/json_rpc",
        "VEYPAY_CONFIRMATIONS": str(args.confirmations),
        "VEYPAY_FINALITY_EXTRA": "50",
        "VEYPAY_POLL_INTERVAL": "1",
        "VEYPAY_WEBHOOK_ALLOW_HTTP": "true",
        "VEYPAY_SHOPIFY_SHOP": SHOPIFY_SHOP,
        "VEYPAY_SHOPIFY_CLIENT_ID": "e2e-client",
        "VEYPAY_SHOPIFY_CLIENT_SECRET": SHOPIFY_SECRET,
        "VEYPAY_SHOPIFY_API_BASE": f"http://127.0.0.1:{receiver.port}",
    }
    db = Database(db_path)
    db.init()
    key = add_api_key(db, "e2e", f"http://127.0.0.1:{receiver.port}/hook", True)
    receiver.secret = key["webhook_secret"]
    gateway = subprocess.Popen(
        [sys.executable, "-m", "veypay", "serve", "--port", str(args.gateway_port)], env=env)
    api = httpx.Client(base_url=base, timeout=30, trust_env=False,
                       headers={"Authorization": f"Bearer {key['api_key']}"})
    try:
        wait_for("gateway", lambda: _up(api))
        status = api.get("/api/v1/status").json()
        log(f"gateway up: {status}")
        assert status["view_only"] is True

        def create(**body) -> dict:
            response = api.post("/api/v1/invoices", json=body)
            assert response.status_code == 201, response.text
            return response.json()

        def state(invoice_id: str) -> str:
            return api.get(f"/api/v1/invoices/{invoice_id}").json()["status"]

        # 1. Exact payment: pending -> seen -> confirmed.
        one = create(amount_vey="1.5", description="E2E order 1", external_id="order-1")
        assert one["status"] == "pending" and one["uri"].startswith("veylorah:")
        page = httpx.get(one["payment_url"], trust_env=False)
        assert page.status_code == 200 and one["address"] in page.text
        txid = chain.pay(one["address"], int(one["amount_atomic"]))
        log(f"invoice 1 {one['id']}: paid in tx {txid}")
        wait_for("invoice 1 seen", lambda: state(one["id"]) == "seen")
        wait_for("invoice.seen webhook", lambda: "invoice.seen" in receiver.types_for(one["id"]))
        # Mine one block at a time and check every snapshot: the invoice is paid
        # exactly when its payment has the required number of confirmations.
        snapshots = []
        for _ in range(200):
            snap = api.get(f"/api/v1/invoices/{one['id']}").json()
            snapshots.append((snap["status"], snap["confirmations"]))
            assert snap["paid"] == (snap["confirmations"] >= args.confirmations), snapshots
            if snap["paid"]:
                break
            chain.mine(1)
            time.sleep(1.5)
        assert snapshots[-1][0] == "confirmed", snapshots
        assert any(status == "seen" and 0 < confs < args.confirmations
                   for status, confs in snapshots), snapshots
        log(f"invoice 1 snapshots (status, confirmations): {snapshots}")
        wait_for("invoice.confirmed webhook",
                 lambda: "invoice.confirmed" in receiver.types_for(one["id"]))
        final = api.get(f"/api/v1/invoices/{one['id']}").json()
        assert final["paid"] and final["payments"][0]["txid"] == txid
        assert final["confirmations"] >= args.confirmations
        log(f"invoice 1 confirmed with {final['confirmations']} confirmations")

        # 2. Part payment, then the rest.
        two = create(amount_vey="2", external_id="order-2")
        chain.pay(two["address"], 800_000_000_000)
        wait_for("invoice 2 underpaid", lambda: state(two["id"]) == "underpaid")
        chain.mine(1)
        due = int(api.get(f"/api/v1/invoices/{two['id']}").json()["due_atomic"])
        assert due == 1_200_000_000_000
        chain.pay(two["address"], due)
        wait_for("invoice 2 seen", lambda: state(two["id"]) == "seen")
        chain.mine(args.confirmations)
        wait_for("invoice 2 confirmed", lambda: state(two["id"]) == "confirmed")
        assert receiver.types_for(two["id"]) == [
            "invoice.underpaid", "invoice.seen", "invoice.confirmed"]
        log("invoice 2 confirmed after a part payment and a top-up")

        # 3. Overpayment.
        three = create(amount_vey="0.5", external_id="order-3")
        chain.pay(three["address"], 700_000_000_000)
        chain.mine(args.confirmations)
        wait_for("invoice 3 overpaid", lambda: state(three["id"]) == "overpaid")
        log("invoice 3 overpaid")

        # 4. Expiry without payment.
        four = create(amount_vey="1", expires_in=300)
        assert api.post(f"/api/v1/invoices/{four['id']}/cancel").status_code == 200
        wait_for("invoice 4 expired", lambda: state(four["id"]) == "expired")
        wait_for("invoice.expired webhook",
                 lambda: "invoice.expired" in receiver.types_for(four["id"]))
        log("invoice 4 expired")

        # 5. Shopify: order webhook -> invoice -> payment -> order marked as paid.
        subprocess.run([sys.executable, "-m", "veypay", "set-rate", "GBP", "0.5"],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        order = {"id": 900100200300, "name": "#E2E1", "confirmation_number": "E2ECONF99",
                 "currency": "GBP", "total_price": "1.00", "total_outstanding": "1.00",
                 "financial_status": "pending", "payment_gateway_names": ["Pay with VEY"]}
        body = json.dumps(order).encode()
        mac = base64.b64encode(hmac.new(SHOPIFY_SECRET.encode(), body, hashlib.sha256).digest())
        hook = httpx.post(f"{base}/integrations/shopify/webhooks", content=body, trust_env=False,
                          headers={"X-Shopify-Hmac-Sha256": mac.decode(),
                                   "X-Shopify-Topic": "orders/create",
                                   "X-Shopify-Shop-Domain": SHOPIFY_SHOP})
        assert hook.json() == {"invoice": "created"}, hook.text
        redirect = httpx.get(f"{base}/integrations/shopify/pay", trust_env=False,
                             params={"order": "gid://shopify/Order/900100200300",
                                     "key": "E2ECONF99"})
        assert redirect.status_code == 303
        shop_invoice = redirect.headers["location"].rsplit("/", 1)[1]
        public = httpx.get(f"{base}/pay/{shop_invoice}/status", trust_env=False).json()
        assert public["amount_vey"] == "2"
        chain.pay(public["address"], 2_000_000_000_000)
        chain.mine(args.confirmations)
        wait_for("Shopify order marked as paid",
                 lambda: receiver.marked_paid == ["gid://shopify/Order/900100200300"])
        log("Shopify order marked as paid after its invoice confirmed")

        # 6. Reorganisation: the blocks holding a confirmed payment are removed.
        six = create(amount_vey="0.75", external_id="order-6")
        six_tx = chain.pay(six["address"], int(six["amount_atomic"]))
        wait_for("invoice 6 seen", lambda: state(six["id"]) == "seen")
        chain.mine(args.confirmations)
        wait_for("invoice 6 confirmed", lambda: state(six["id"]) == "confirmed")
        # Remove every block from the one holding the payment up to the tip.
        tx_height = api.get(f"/api/v1/invoices/{six['id']}").json()["payments"][0]["height"]
        depth = chain.height() - tx_height
        chain.http.post(f"{args.node}/pop_blocks", json={"nblocks": depth})
        # Depending on whether the node returns the transactions to its pool, the
        # invoice drops to "seen" or straight to "pending"; either way it is no
        # longer paid and the revert is announced.
        wait_for("invoice 6 no longer confirmed after the reorg",
                 lambda: state(six["id"]) in ("seen", "pending"))
        reverted = api.get(f"/api/v1/invoices/{six['id']}").json()
        assert not reverted["paid"] and reverted["confirmations"] == 0
        # ...and then the transaction is dropped from the pool altogether.
        chain.rpc(args.node, "flush_txpool", {"txids": [six_tx]})
        wait_for("invoice 6 back to pending", lambda: state(six["id"]) == "pending")
        wait_for("reorg webhooks", lambda: receiver.types_for(six["id"])[:2]
                 == ["invoice.seen", "invoice.confirmed"]
                 and receiver.types_for(six["id"])[-1] == "invoice.pending")
        back = [e for e in receiver.events if e["data"]["id"] == six["id"]][2]
        assert back["previous_status"] == "confirmed"
        log(f"invoice 6: confirmed, then reverted by a {depth}-block reorg, then unpaid again")

        time.sleep(3)
        assert receiver.bad_signatures == 0, "a webhook arrived with a bad signature"
        assert receiver.replays == 0, "an event was delivered twice after a 2xx"
        assert not receiver.fail_first, "the forced first failure never happened"
        with db.read() as conn:
            retried = conn.execute(
                "SELECT COUNT(*) FROM webhook_deliveries WHERE attempts > 1 AND "
                "delivered_at IS NOT NULL").fetchone()[0]
            undelivered = conn.execute(
                "SELECT COUNT(*) FROM webhook_deliveries WHERE delivered_at IS NULL"
            ).fetchone()[0]
        assert retried >= 1 and undelivered == 0
        log(f"{len(receiver.events)} signed webhooks verified; {retried} needed a retry")
        log("PASS")
        return 0
    finally:
        gateway.terminate()
        gateway.wait(timeout=20)


def _up(api: httpx.Client) -> bool:
    try:
        return api.get("/api/v1/health").status_code == 200
    except httpx.HTTPError:
        return False


if __name__ == "__main__":
    sys.exit(main())
