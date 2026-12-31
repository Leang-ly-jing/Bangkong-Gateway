import asyncio
import logging
import time
from decimal import Decimal

from sqlalchemy import select

from app.clients import stripe_client
from app.clients.order_client import OrderClient, OrderServiceError
from app.config import settings
from app.db import Payment, Session
from app.services import stripe_webhook


def matches(p: Payment, tx: dict) -> bool:
    return (tx.get("toAccountId") == settings.bakong_account_id
            and tx.get("currency") == p.currency
            and Decimal(str(tx.get("amount"))) == p.amount)


async def find_paid(client, md5s: list[str]) -> dict:
    """returns {md5: transaction}"""
    if len(md5s) == 1:
        res = await client.check_by_md5(md5s[0])
        return {md5s[0]: res.data} if res.responseCode == 0 else {}
    res = await client.check_by_md5_list(md5s)
    paid = {}
    for item in res.data or []:
        if item.get("status") == "SUCCESS":
            tx = item.get("data") or (await client.check_by_md5(item["md5"])).data
            paid[item["md5"]] = tx
    return paid


async def sync_paid_orders(order_client: OrderClient) -> None:
    async with Session() as db:
        unsynced = (await db.scalars(
            select(Payment)
            .where(Payment.status == "PAID", Payment.order_synced.is_(False))
            .order_by(Payment.id).limit(50))).all()
        for p in unsynced:
            try:
                await order_client.mark_order_paid(
                    p.order_id, p.id, p.method, p.transaction_ref
                )
                p.order_synced = True
            except OrderServiceError:
                logging.exception("failed to sync paid order %s", p.order_id)
        if unsynced:
            await db.commit()


async def check_pending_stripe(order_client: OrderClient) -> None:
    async with Session() as db:
        rows = (await db.scalars(
            select(Payment)
            .where(
                Payment.method == "STRIPE",
                Payment.status == "PENDING",
                Payment.transaction_ref.is_not(None),
            )
            .order_by(Payment.id.desc())
            .limit(20))).all()
    for p in rows:
        try:
            session = await stripe_client.retrieve_session(p.transaction_ref)
            await stripe_webhook.apply_session_status(session, order_client)
        except stripe_client.StripeClientError:
            logging.exception("stripe fallback check failed for payment %s", p.id)


async def check_bakong_payment(
    client, order_client: OrderClient, payment_id: int
) -> Payment | None:
    async with Session() as db:
        p = await db.get(Payment, payment_id)
        if not p or p.method != "BAKONG" or p.status != "PENDING" or not p.md5:
            return p
        res = await client.check_by_md5(p.md5)
        if res.responseCode == 0 and res.data and matches(p, res.data):
            p.status, p.transaction_ref = "PAID", res.data["hash"]
            await db.commit()
        elif time.time() * 1000 > p.expires_at_ms:
            p.status = "EXPIRED"
            await db.commit()

    if p.status == "PAID" and not p.order_synced:
        await sync_paid_orders(order_client)
        async with Session() as db:
            p = await db.get(Payment, payment_id)
    return p


_EXPIRY_GRACE_MS = 120_000  # 2 min grace window to catch last-second scans


async def check_pending(client, order_client: OrderClient) -> bool:
    has_pending_bakong = False
    async with Session() as db:
        rows = (await db.scalars(
            select(Payment)
            .where(Payment.method == "BAKONG", Payment.status == "PENDING")
            .order_by(Payment.id).limit(50))).all()
        if rows:
            now_ms = int(time.time() * 1000)
            active = []
            expired_dirty = False
            for p in rows:
                if p.expires_at_ms and now_ms > p.expires_at_ms + _EXPIRY_GRACE_MS:
                    p.status = "EXPIRED"
                    expired_dirty = True
                else:
                    active.append(p)
            if expired_dirty:
                await db.commit()

            if active:
                has_pending_bakong = True
                paid = await find_paid(client, [p.md5 for p in active])
                for p in active:
                    tx = paid.get(p.md5)
                    if tx and matches(p, tx):
                        p.status, p.transaction_ref = "PAID", tx["hash"]
                    elif p.expires_at_ms and now_ms > p.expires_at_ms:
                        p.status = "EXPIRED"
                await db.commit()
                has_pending_bakong = any(p.status == "PENDING" for p in active)

    await check_pending_stripe(order_client)
    await sync_paid_orders(order_client)
    return has_pending_bakong


async def poll(client, order_client: OrderClient, wake: asyncio.Event) -> None:
    delay = 10
    while True:
        try:
            await asyncio.wait_for(wake.wait(), timeout=delay)
            wake.clear()
            delay = 10
            continue
        except TimeoutError:
            pass
        try:
            has_pending_bakong = await check_pending(client, order_client)
            delay = 15 if has_pending_bakong else min(delay * 2, 300)
        except Exception:
            logging.exception("payment poll failed")
            # Keep retrying every 30s if we still have active PENDING Bakong QRs
            delay = 30 if await _has_active_bakong() else min(delay * 2, 300)


async def _has_active_bakong() -> bool:
    now_ms = int(time.time() * 1000)
    async with Session() as db:
        found = await db.scalar(
            select(Payment.id)
            .where(
                Payment.method == "BAKONG",
                Payment.status == "PENDING",
                Payment.expires_at_ms >= now_ms - _EXPIRY_GRACE_MS,
            )
            .limit(1)
        )
    return found is not None
