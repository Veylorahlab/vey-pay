from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from veypay import security
from veypay.app import create_app
from veypay.config import Settings
from veypay.pages import add_api_key
from veypay.wallet import Transfer

ADMIN_PASSWORD = "correct horse battery"


class FakeWallet:
    """Stands in for the wallet RPC: a chain height and a list of transfers."""

    def __init__(self):
        self.height = 1000
        self.next_index = 1
        self.transfers: list[Transfer] = []
        self.view_only = True
        self.fail = False

    def _check(self):
        if self.fail:
            from veypay.wallet import WalletError
            raise WalletError("wallet RPC down")

    async def close(self):
        pass

    async def get_version(self):
        self._check()
        return {"wallet_open": True, "watch_only": self.view_only, "network": "testnet"}

    async def is_view_only(self):
        return self.view_only

    async def get_height(self):
        self._check()
        return self.height

    async def refresh(self):
        self._check()

    async def create_address(self, account_index, label):
        self._check()
        index = self.next_index
        self.next_index += 1
        return f"Vaddr{index:05d}", index

    async def incoming_transfers(self, account_index, indices=None, min_height=0):
        self._check()
        return [t for t in self.transfers if indices is None or t.address_index in indices]

    # Test helpers ---------------------------------------------------------
    def pay(self, index, amount, txid="tx1", height=0, unlock_time=0, double_spend=False):
        self.transfers = [t for t in self.transfers if t.txid != txid]
        self.transfers.append(Transfer(txid, index, amount, height, unlock_time, double_spend))

    def mine(self, txid, blocks=1):
        """Confirm a pool transaction in the next block, then add more blocks."""
        self.height += 1
        self.transfers = [
            Transfer(t.txid, t.address_index, t.amount_atomic, self.height - 1, t.unlock_time,
                     t.double_spend_seen) if t.txid == txid and t.height == 0 else t
            for t in self.transfers
        ]
        self.height += blocks - 1


@pytest.fixture
def settings(tmp_path):
    return Settings(
        db_path=str(tmp_path / "test.sqlite3"),
        public_url="https://pay.example.test",
        secret_key="k" * 40,
        admin_password_hash=_ADMIN_HASH,
        run_worker=False,
        confirmations=3,
        finality_extra=2,
        shopify_shop="demo-shop.myshopify.com",
        shopify_client_id="client-id",
        shopify_client_secret="client-secret",
    )


_ADMIN_HASH = security.hash_password(ADMIN_PASSWORD)


@pytest.fixture
def wallet():
    return FakeWallet()


@pytest.fixture
def app(settings, wallet):
    return create_app(settings, wallet=wallet)


@pytest.fixture
def client(app):
    with TestClient(app, base_url="https://pay.example.test") as test_client:
        yield test_client


@pytest.fixture
def key(app):
    return add_api_key(app.state.db, "test shop", "https://shop.example.test/hook", False)


@pytest.fixture
def auth(key):
    return {"Authorization": f"Bearer {key['api_key']}"}


@pytest.fixture
def now():
    return int(time.time())
