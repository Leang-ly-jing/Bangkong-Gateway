import logging

from sqlalchemy import select

from app.clients.order_client import OrderClient, OrderServiceError
from app.db import Payment, Session


async def apply_session_status(
    obj,
    order_client: OrderClient,
    event_type: str | None = None,
) -> Payment | None:
    async with Session() as db:
        p = await db.scalar(select(Payment).where(
            Payment.method == "STRIPE", Payment.transaction_ref == obj.id))
        if not p:
            return None

        changed = False
        if p.status != "PAID":
            is_paid_event = event_type in (
                None,
                "checkout.session.completed",
                "checkout.session.async_payment_succeeded",
            )
            if (is_paid_event
                    and obj.payment_status == "paid"
                    and obj.amount_total == int(p.amount * 100)
                    and obj.currency.upper() == p.currency):
                p.status = "PAID"
                changed = True
            elif event_type == "checkout.session.async_payment_failed":
                p.status = "FAILED"
                changed = True
            elif event_type == "checkout.session.expired" or getattr(obj, "status", None) == "expired":
                p.status = "EXPIRED"
                changed = True
            if changed:
                await db.commit()

        if p.status == "PAID" and not p.order_synced:
            try:
                await order_client.mark_order_paid(
                    p.order_id, p.id, p.method, p.transaction_ref
                )
                p.order_synced = True
                await db.commit()
            except OrderServiceError:
                logging.exception("failed to sync stripe order %s", p.order_id)

        return p


async def handle(event, order_client: OrderClient) -> None:
    if not event.type.startswith("checkout.session."):
        return
    await apply_session_status(event.data.object, order_client, event.type)
