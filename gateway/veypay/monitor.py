"""Watches the wallet for payments to open invoices and updates their status."""

from __future__ import annotations

import asyncio
import logging
import time

from . import webhooks
from .config import Settings
from .db import Database
from .invoices import PAID_STATUSES, PENDING, SEEN, Payment, assess
from .wallet import Transfer, WalletError, WalletRPC

log = logging.getLogger("veypay.monitor")

# Above this many open invoices the wallet is asked for all subaddresses at once.
MAX_INDEX_FILTER = 400


async def poll_once(db: Database, wallet: WalletRPC, settings: Settings,
                    now: int | None = None) -> int:
    """Run one pass over all open invoices. Returns how many changed status."""
    now = int(time.time()) if now is None else now
    with db.read() as conn:
        open_invoices = conn.execute(
            "SELECT * FROM invoices WHERE finalized_at IS NULL").fetchall()
    if not open_invoices:
        return 0

    await wallet.refresh()
    height = await wallet.get_height()
    indices = [row["address_index"] for row in open_invoices]
    min_height = max(min(row["created_height"] for row in open_invoices) - 1, 0)
    transfers = await wallet.incoming_transfers(
        settings.account_index,
        indices if len(indices) <= MAX_INDEX_FILTER else None,
        min_height,
    )
    by_index: dict[int, list[Transfer]] = {}
    for transfer in transfers:
        by_index.setdefault(transfer.address_index, []).append(transfer)

    changed = 0
    for row in open_invoices:
        payments = _to_payments(by_index.get(row["address_index"], []), height)
        result = assess(
            amount_atomic=row["amount_atomic"],
            required=row["confirmations_required"],
            expires_at=row["expires_at"],
            payments=payments,
            now=now,
            tolerance=settings.underpay_tolerance_atomic,
            finality_extra=settings.finality_extra,
            late_seconds=settings.late_payment_hours * 3600,
        )
        with db.tx() as conn:
            known = {r["txid"]: r["first_seen_at"] for r in conn.execute(
                "SELECT txid, first_seen_at FROM payments WHERE invoice_id = ?", (row["id"],))}
            # Replace the stored payments with what the wallet reports now, so a
            # transaction dropped from the pool or reorganised away is forgotten.
            conn.execute("DELETE FROM payments WHERE invoice_id = ?", (row["id"],))
            conn.executemany(
                "INSERT INTO payments(invoice_id, txid, amount_atomic, height, confirmations, "
                "countable, first_seen_at) VALUES (?,?,?,?,?,?,?)",
                [(row["id"], p.txid, p.amount_atomic, p.height, p.confirmations,
                  int(p.countable), known.get(p.txid, now)) for p in payments],
            )
            status_changed = result.status != row["status"]
            late = row["paid_after_expiry"] or int(
                status_changed and result.status in (SEEN, *PAID_STATUSES)
                and row["status"] not in (SEEN, *PAID_STATUSES) and now >= row["expires_at"])
            seen_at = row["seen_at"]
            if result.received_atomic > 0 and seen_at is None:
                seen_at = now
            confirmed_at = row["confirmed_at"]
            if result.status in PAID_STATUSES:
                confirmed_at = confirmed_at or now
            else:
                confirmed_at = None
            conn.execute(
                "UPDATE invoices SET status = ?, received_atomic = ?, confirmed_atomic = ?, "
                "seen_at = ?, confirmed_at = ?, paid_after_expiry = ?, finalized_at = ? "
                "WHERE id = ?",
                (result.status, result.received_atomic, result.confirmed_atomic, seen_at,
                 confirmed_at, late, now if result.final else None, row["id"]),
            )
            if status_changed:
                changed += 1
                webhooks.enqueue(conn, settings, row["id"], previous_status=row["status"],
                                 now=now)
        if status_changed:
            if result.status == PENDING and row["status"] != PENDING:
                log.warning("invoice %s moved back from %s to pending (payment no longer "
                            "visible to the wallet)", row["id"][:8], row["status"])
            else:
                log.info("invoice %s: %s -> %s", row["id"][:8], row["status"], result.status)
    return changed


def _to_payments(transfers: list[Transfer], height: int) -> list[Payment]:
    merged: dict[str, Payment] = {}
    for t in transfers:
        confirmations = max(height - t.height, 0) if t.height > 0 else 0
        # Outputs with a custom unlock time or a seen double spend are recorded
        # but never counted towards the invoice.
        countable = t.unlock_time == 0 and not t.double_spend_seen
        if t.txid in merged:
            previous = merged[t.txid]
            merged[t.txid] = Payment(t.txid, previous.amount_atomic + t.amount_atomic,
                                     t.height, confirmations,
                                     previous.countable and countable)
        else:
            merged[t.txid] = Payment(t.txid, t.amount_atomic, t.height, confirmations, countable)
    return list(merged.values())


async def run(db: Database, wallet: WalletRPC, settings: Settings, stop: asyncio.Event,
              extra_tasks=()) -> None:
    """Background loop: poll the wallet, deliver webhooks, run integrations."""
    wallet_ok = True
    while not stop.is_set():
        try:
            await poll_once(db, wallet, settings)
            if not wallet_ok:
                log.info("wallet RPC is reachable again")
                wallet_ok = True
        except WalletError as exc:
            if wallet_ok:
                log.error("wallet RPC problem, will keep retrying: %s", exc)
            wallet_ok = False
        except Exception:
            log.exception("unexpected error while polling the wallet")
        for task in (webhooks.deliver_due, *extra_tasks):
            try:
                await task(db, settings)
            except Exception:
                log.exception("background task %s failed", getattr(task, "__name__", task))
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.poll_interval)
        except TimeoutError:
            pass
