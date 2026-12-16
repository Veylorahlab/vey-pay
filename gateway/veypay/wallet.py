"""Client for the Veylorah wallet RPC (``veylorah-wallet-rpc``).

Only read-style calls and address creation are used. The gateway never asks
the wallet to sign or send anything, and by default refuses to run against a
wallet that holds a spend key.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx


class WalletError(RuntimeError):
    """The wallet RPC failed or returned an error."""


@dataclass(frozen=True)
class Transfer:
    txid: str
    address_index: int
    amount_atomic: int
    height: int  # 0 while the transaction is still in the pool
    unlock_time: int
    double_spend_seen: bool


class WalletRPC:
    def __init__(self, url: str, user: str = "", password: str = "", timeout: float = 30.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        auth = httpx.DigestAuth(user, password) if user else None
        self._url = url
        self._client = httpx.AsyncClient(auth=auth, timeout=timeout, transport=transport,
                                         trust_env=False)

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, params: dict | None = None) -> dict:
        body = {"jsonrpc": "2.0", "id": "0", "method": method, "params": params or {}}
        try:
            response = await self._client.post(self._url, json=body)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Never include the request body: it can carry a wallet password.
            raise WalletError(f"wallet RPC {method} failed: {type(exc).__name__}") from exc
        if "error" in data:
            message = str(data["error"].get("message", ""))[:200]
            raise WalletError(f"wallet RPC {method} error: {message}")
        return data.get("result", {})

    async def get_version(self) -> dict:
        return await self.call("get_version")

    async def is_view_only(self) -> bool:
        """True when the open wallet cannot spend."""
        version = await self.get_version()
        if "watch_only" in version:
            return bool(version["watch_only"])
        try:
            key = (await self.call("query_key", {"key_type": "spend_key"})).get("key", "")
        except WalletError:
            return True
        return set(key) <= {"0"}

    async def open_wallet(self, filename: str, password: str = "") -> None:
        await self.call("open_wallet", {"filename": filename, "password": password})

    async def create_view_only(self, filename: str, address: str, view_key: str,
                               password: str = "", restore_height: int = 0) -> str:
        result = await self.call("generate_from_keys", {
            "filename": filename, "address": address, "viewkey": view_key,
            "password": password, "restore_height": restore_height,
        })
        return result.get("address", "")

    async def get_height(self) -> int:
        return int((await self.call("get_height"))["height"])

    async def refresh(self) -> None:
        await self.call("refresh")

    async def primary_address(self, account_index: int) -> str:
        return (await self.call("get_address", {"account_index": account_index}))["address"]

    async def create_address(self, account_index: int, label: str) -> tuple[str, int]:
        result = await self.call("create_address",
                                 {"account_index": account_index, "label": label})
        return result["address"], int(result["address_index"])

    async def incoming_transfers(self, account_index: int, indices: list[int] | None = None,
                                 min_height: int = 0) -> list[Transfer]:
        """Incoming transfers (confirmed and in the pool) for the given subaddresses."""
        params: dict = {"in": True, "pool": True, "account_index": account_index}
        if indices:
            params["subaddr_indices"] = indices
        if min_height > 0:
            # Pool entries are always returned; this only trims old confirmed ones.
            params["filter_by_height"] = True
            params["min_height"] = min_height
        result = await self.call("get_transfers", params)
        transfers = []
        for kind in ("in", "pool"):
            for entry in result.get(kind, []):
                index = entry.get("subaddr_index", {})
                if int(index.get("major", -1)) != account_index:
                    continue
                transfers.append(Transfer(
                    txid=str(entry["txid"]),
                    address_index=int(index["minor"]),
                    amount_atomic=int(entry["amount"]),
                    height=int(entry.get("height", 0)) if kind == "in" else 0,
                    unlock_time=int(entry.get("unlock_time", 0)),
                    double_spend_seen=bool(entry.get("double_spend_seen", False)),
                ))
        return transfers
