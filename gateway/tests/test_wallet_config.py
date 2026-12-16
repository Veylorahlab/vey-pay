import asyncio
import json

import httpx
import pytest

from veypay.config import ConfigError, load_settings
from veypay.wallet import WalletError, WalletRPC


def rpc(handler):
    return WalletRPC("http://wallet.test/json_rpc", transport=httpx.MockTransport(handler))


def test_incoming_transfers_are_parsed():
    def handler(request):
        body = json.loads(request.content)
        assert body["method"] == "get_transfers"
        assert body["params"] == {"in": True, "pool": True, "account_index": 0,
                                  "subaddr_indices": [2], "filter_by_height": True,
                                  "min_height": 50}
        return httpx.Response(200, json={"result": {
            "in": [{"txid": "aa", "amount": 5, "height": 60, "unlock_time": 0,
                    "subaddr_index": {"major": 0, "minor": 2}}],
            "pool": [{"txid": "bb", "amount": 7, "height": 0, "double_spend_seen": True,
                      "subaddr_index": {"major": 0, "minor": 2}},
                     {"txid": "cc", "amount": 9, "subaddr_index": {"major": 1, "minor": 2}}],
        }})

    transfers = asyncio.run(rpc(handler).incoming_transfers(0, [2], 50))
    assert [(t.txid, t.amount_atomic, t.height, t.double_spend_seen) for t in transfers] == [
        ("aa", 5, 60, False), ("bb", 7, 0, True)]


def test_errors_do_not_leak_request_contents():
    def handler(request):
        return httpx.Response(200, json={"error": {"code": -1, "message": "boom"}})

    with pytest.raises(WalletError) as caught:
        asyncio.run(rpc(handler).open_wallet("w", "hunter2-password"))
    assert "hunter2" not in str(caught.value) and "boom" in str(caught.value)

    def refuse(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(WalletError) as caught:
        asyncio.run(rpc(refuse).open_wallet("w", "hunter2-password"))
    assert "hunter2" not in str(caught.value)


def test_view_only_detection():
    def answer(result):
        return rpc(lambda request: httpx.Response(200, json={"result": result}))

    assert asyncio.run(answer({"watch_only": True}).is_view_only()) is True
    assert asyncio.run(answer({"watch_only": False}).is_view_only()) is False

    def without_flag(request):
        method = json.loads(request.content)["method"]
        if method == "get_version":
            return httpx.Response(200, json={"result": {"version": 1}})
        return httpx.Response(200, json={"result": {"key": "ab" * 32}})

    assert asyncio.run(rpc(without_flag).is_view_only()) is False


def test_settings_validation(tmp_path):
    good = {"VEYPAY_SECRET_KEY": "s" * 40}
    assert load_settings(good).confirmations == 10
    assert load_settings(good).require_view_only is True
    with pytest.raises(ConfigError):
        load_settings({})
    with pytest.raises(ConfigError):
        load_settings({**good, "VEYPAY_CONFIRMATIONS": "0"})
    with pytest.raises(ConfigError):
        load_settings({**good, "VEYPAY_PUBLIC_URL": "ftp://x"})
    with pytest.raises(ConfigError):
        load_settings({**good, "VEYPAY_SHOPIFY_SHOP": "evil.example.com"})
    secret_file = tmp_path / "secret"
    secret_file.write_text("f" * 40 + "\n")
    assert load_settings({"VEYPAY_SECRET_KEY_FILE": str(secret_file)}).secret_key == "f" * 40


def test_secrets_stay_out_of_repr():
    settings = load_settings({"VEYPAY_SECRET_KEY": "s" * 40,
                              "VEYPAY_WALLET_RPC_PASSWORD": "rpc-pass-123"})
    assert "rpc-pass-123" not in repr(settings) and "s" * 40 not in repr(settings)
