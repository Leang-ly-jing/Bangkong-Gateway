import time
from pathlib import Path

import stripe
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.auth import AuthContext, require_jwt
from app.clients import stripe_client
from app.clients.bakong import BakongError
from app.clients.order_client import (OrderClient, OrderNotFoundError,
                                      OrderServiceError)
from app.config import settings
from app.db import Payment, Session
from app.schemas.payment import (PaymentConfigResponse, PaymentRequest,
                                 PaymentResponse, StatusResponse,
                                 WebhookResponse)
from app.services import poller, stripe_webhook
from app.services.khqr.generate import generate, md5, to_png

router = APIRouter(prefix="/api/payments", tags=["payments"])

_BAKONG_CHECK_COOLDOWN_SECONDS = 10.0
_last_bakong_check: dict[int, float] = {}


def png_path(digest: str) -> Path:
    return Path(settings.qr_dir) / f"{digest}.png"


async def get_or_404(payment_id: int) -> Payment:
    async with Session() as db:
        payment = await db.get(Payment, payment_id)
    if not payment:
        raise HTTPException(404, "payment not found")
    return payment


async def save(payment: Payment) -> None:
    async with Session() as db:
        db.add(payment)
        await db.commit()


# Must stay above /{payment_id} so "config" is not parsed as an int ID.
@router.get("/config", response_model=PaymentConfigResponse)
async def payment_config():
    return PaymentConfigResponse(
        stripe_publishable_key=settings.stripe_publishable_key
    )


@router.post("", response_model=PaymentResponse, status_code=201)
async def create_payment(
    data: PaymentRequest,
    request: Request,
    auth: AuthContext = Depends(require_jwt),
):
    orders: OrderClient = request.app.state.orders
    try:
        order = await orders.get_order(data.order_id, bearer_token=auth.token)
    except OrderNotFoundError:
        raise HTTPException(404, "order not found")
    except OrderServiceError as e:
        raise HTTPException(502, str(e))

    if order.status == "PAID":
        raise HTTPException(409, "order already paid")
    if order.status in ("CANCELLED", "CANCELLING"):
        raise HTTPException(409, f"order is {order.status.lower()}")

    canonical_order_id = order.order_id
    async with Session() as db:
        paid = await db.scalar(select(Payment.id).where(
            Payment.order_id == canonical_order_id,
            Payment.status == "PAID").limit(1))
    if paid:
        raise HTTPException(409, "order already paid")

    payment = Payment(
        order_id=canonical_order_id,
        amount=order.price,
        currency=order.currency,
        method=data.method,
    )

    if data.method == "STRIPE":
        if order.currency != "USD":
            raise HTTPException(422, "Stripe payments use USD")
        try:
            session = await stripe_client.create_session(
                canonical_order_id, order.price, order.currency, data.ui_mode)
        except stripe_client.StripeClientError as e:
            raise HTTPException(502, str(e))
        payment.transaction_ref = session.id
        await save(payment)
        return PaymentResponse(
            payment_id=payment.id,
            order_id=payment.order_id,
            amount=payment.amount,
            currency=payment.currency,
            method="STRIPE",
            status=payment.status,
            client_secret=session.client_secret,
            checkout_url=session.url,
        )

    try:
        qr, expires = generate(
            account_id=settings.bakong_account_id,
            merchant_name=settings.merchant_name,
            merchant_city=settings.merchant_city,
            amount=order.price,
            currency=order.currency,
            bill_number=canonical_order_id,
            ttl_seconds=settings.khqr_ttl_seconds,
        )
    except ValueError as e:
        raise HTTPException(422, str(e))
    payment.qr, payment.md5, payment.expires_at_ms = qr, md5(qr), expires
    to_png(qr, png_path(payment.md5))
    await save(payment)
    request.app.state.wake.set()
    return PaymentResponse(
        payment_id=payment.id,
        order_id=payment.order_id,
        amount=payment.amount,
        currency=payment.currency,
        method="BAKONG",
        status=payment.status,
        expires_at_ms=expires,
        qr_url=f"/api/payments/{payment.id}/qr",
    )


@router.post("/webhooks/stripe", response_model=WebhookResponse)
async def stripe_events(request: Request, stripe_signature: str = Header()):
    try:
        event = stripe_client.parse_event(await request.body(), stripe_signature)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "invalid signature")
    await stripe_webhook.handle(event, request.app.state.orders)
    return WebhookResponse(received=True)


@router.get("/{payment_id}", response_model=StatusResponse)
async def payment_status(
    payment_id: int,
    request: Request,
    check: bool = False,
    _auth: AuthContext = Depends(require_jwt),
):
    p = await get_or_404(payment_id)
    if p.method == "STRIPE" and p.transaction_ref and (p.status == "PENDING" or not p.order_synced):
        try:
            session = await stripe_client.retrieve_session(p.transaction_ref)
            updated = await stripe_webhook.apply_session_status(
                session, request.app.state.orders
            )
            if updated:
                p = updated
        except stripe_client.StripeClientError:
            pass
    elif check and p.method == "BAKONG" and p.status == "PENDING":
        now = time.monotonic()
        last = _last_bakong_check.get(payment_id, 0.0)
        if now - last >= _BAKONG_CHECK_COOLDOWN_SECONDS:
            _last_bakong_check[payment_id] = now
            try:
                updated = await poller.check_bakong_payment(
                    request.app.state.bakong,
                    request.app.state.orders,
                    payment_id,
                )
                if updated:
                    p = updated
            except BakongError as e:
                raise HTTPException(503, f"Bakong API unavailable: {e}")
    return StatusResponse(
        payment_id=p.id,
        order_id=p.order_id,
        amount=p.amount,
        currency=p.currency,
        method=p.method,
        status=p.status,
        transaction_ref=p.transaction_ref,
    )


@router.get("/{payment_id}/qr", response_class=FileResponse)
async def qr_image(payment_id: int):
    p = await get_or_404(payment_id)
    if not p.qr:
        raise HTTPException(404, "no QR for this payment")
    path = png_path(p.md5)
    if not path.exists():
        to_png(p.qr, path)
    return FileResponse(path, media_type="image/png")
