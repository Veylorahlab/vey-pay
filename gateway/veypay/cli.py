"""Command line tool: ``veypay <command>``."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import secrets
import sys
import time

from . import invoices, money, security
from .config import ConfigError, load_settings
from .db import Database
from .wallet import WalletError, WalletRPC


def _db() -> Database:
    db = Database(load_settings().db_path)
    db.init()
    return db


def cmd_serve(args) -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs every request URL at INFO level; keep those out of the log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # Request logs would record full invoice IDs, which open the payment pages.
    uvicorn.run("veypay.app:create_app", factory=True, host=args.host, port=args.port,
                proxy_headers=True, access_log=False,
                forwarded_allow_ips=os.environ.get("VEYPAY_FORWARDED_ALLOW_IPS", "127.0.0.1"))


def cmd_generate_secret(_args) -> None:
    print(secrets.token_urlsafe(48))


def cmd_hash_password(_args) -> None:
    first = getpass.getpass("New admin password (12+ characters): ")
    if first != getpass.getpass("Repeat: "):
        sys.exit("passwords do not match")
    try:
        print(security.hash_password(first))
    except ValueError as exc:
        sys.exit(str(exc))


def cmd_create_key(args) -> None:
    from .pages import add_api_key

    settings = load_settings()
    try:
        created = add_api_key(_db(), args.name, args.webhook_url or "",
                              settings.webhook_allow_http)
    except ValueError as exc:
        sys.exit(str(exc))
    print("Store these now. The API key cannot be shown again.")
    print(f"API key:        {created['api_key']}")
    print(f"Webhook secret: {created['webhook_secret']}")


def cmd_list_keys(_args) -> None:
    with _db().read() as conn:
        for row in conn.execute("SELECT * FROM api_keys ORDER BY id"):
            state = "revoked" if row["revoked_at"] else "active"
            print(f"{row['id']:>4}  {row['prefix']}...  {state:8}  {row['name']}  "
                  f"{row['webhook_url']}")


def cmd_revoke_key(args) -> None:
    with _db().tx() as conn:
        cur = conn.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ? AND "
                           "revoked_at IS NULL", (int(time.time()), args.id))
    print("revoked" if cur.rowcount else "no active key with that id")


def cmd_set_rate(args) -> None:
    try:
        invoices.set_rate(_db(), args.currency, args.rate)
    except money.AmountError as exc:
        sys.exit(str(exc))
    print(f"1 VEY = {args.rate} {args.currency.upper()}")


def cmd_rates(_args) -> None:
    for code, rate in invoices.get_rates(_db()).items():
        print(f"1 VEY = {format(rate, 'f')} {code}")


def cmd_invoices(args) -> None:
    sql, params = "SELECT * FROM invoices", []
    if args.status:
        sql, params = sql + " WHERE status = ?", [args.status]
    sql += " ORDER BY created_at DESC LIMIT ?"
    with _db().read() as conn:
        for row in conn.execute(sql, [*params, args.limit]):
            created = time.strftime("%Y-%m-%d %H:%M", time.gmtime(row["created_at"]))
            print(f"{row['id']}  {created}  {row['status']:9}  "
                  f"{money.format_vey(row['amount_atomic']):>16} VEY  "
                  f"received {money.format_vey(row['received_atomic'])}  {row['external_id']}")


def _wallet() -> WalletRPC:
    settings = load_settings()
    return WalletRPC(settings.wallet_rpc_url, settings.wallet_rpc_user,
                     settings.wallet_rpc_password)


def cmd_wallet_check(_args) -> None:
    async def run() -> None:
        wallet = _wallet()
        try:
            version = await wallet.get_version()
            print(f"network:   {version.get('network', 'unknown')}")
            print(f"open:      {version.get('wallet_open', 'unknown')}")
            print(f"view-only: {await wallet.is_view_only()}")
            print(f"height:    {await wallet.get_height()}")
        finally:
            await wallet.close()

    try:
        asyncio.run(run())
    except WalletError as exc:
        sys.exit(str(exc))


def cmd_wallet_create(args) -> None:
    """Create the view-only wallet inside the wallet RPC's wallet directory."""
    address = args.address
    view_key = getpass.getpass("Secret VIEW key (never the spend key or the seed words): ")
    if len(view_key) != 64 or any(c not in "0123456789abcdef" for c in view_key.lower()):
        sys.exit("a view key is 64 hexadecimal characters")
    settings = load_settings()
    name = args.name or settings.wallet_file or "veypay-view"

    async def run() -> None:
        wallet = _wallet()
        try:
            created = await wallet.create_view_only(name, address, view_key,
                                                    settings.wallet_password, args.restore_height)
            if not await wallet.is_view_only():
                sys.exit("the wallet RPC reports a wallet that can spend; stopping")
            print(f"view-only wallet '{name}' created for {created}")
        finally:
            await wallet.close()

    try:
        asyncio.run(run())
    except WalletError as exc:
        sys.exit(str(exc))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="veypay", description="VEY Pay gateway")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="run the gateway")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    serve.set_defaults(func=cmd_serve)

    sub.add_parser("generate-secret", help="print a random VEYPAY_SECRET_KEY").set_defaults(
        func=cmd_generate_secret)
    sub.add_parser("hash-password", help="hash an admin password").set_defaults(
        func=cmd_hash_password)

    create_key = sub.add_parser("create-key", help="create an API key")
    create_key.add_argument("name")
    create_key.add_argument("--webhook-url", default="")
    create_key.set_defaults(func=cmd_create_key)
    sub.add_parser("list-keys", help="list API keys").set_defaults(func=cmd_list_keys)
    revoke = sub.add_parser("revoke-key", help="revoke an API key")
    revoke.add_argument("id", type=int)
    revoke.set_defaults(func=cmd_revoke_key)

    set_rate = sub.add_parser("set-rate", help="set your price of 1 VEY in a currency")
    set_rate.add_argument("currency")
    set_rate.add_argument("rate")
    set_rate.set_defaults(func=cmd_set_rate)
    sub.add_parser("rates", help="show your rates").set_defaults(func=cmd_rates)

    inv = sub.add_parser("invoices", help="list invoices")
    inv.add_argument("--status", choices=invoices.STATUSES)
    inv.add_argument("--limit", type=int, default=50)
    inv.set_defaults(func=cmd_invoices)

    sub.add_parser("wallet-check", help="check the wallet RPC").set_defaults(func=cmd_wallet_check)
    wallet_create = sub.add_parser("wallet-create-view-only",
                                   help="create the view-only wallet from address + view key")
    wallet_create.add_argument("address")
    wallet_create.add_argument("--name", default="")
    wallet_create.add_argument("--restore-height", type=int, default=0)
    wallet_create.set_defaults(func=cmd_wallet_create)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except ConfigError as exc:
        sys.exit(f"configuration error: {exc}")


if __name__ == "__main__":
    main()
