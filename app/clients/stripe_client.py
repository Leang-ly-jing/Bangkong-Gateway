from decimal import Decimal

import stripe

from app.config import settings


class StripeClientError(Exception):
    pass


async def create_session(order_id: str, amount: Decimal, currency: str,
                         ui_mode: str):
    success = f"{settings.frontend_url}/success?session_id={{CHECKOUT_SESSION_ID}}"
    params = {
        "api_key": settings.stripe_secret_key,
        "mode": "payment",
        "ui_mode": ui_mode,
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": currency.lower(),
                "unit_amount": int(amount * 100),
                "product_data": {"name": f"Order {order_id}"},
            },
        }],
        "metadata": {"order_id": order_id},
    }
    if ui_mode == "hosted_page":
        params["success_url"] = success
        params["cancel_url"] = f"{settings.frontend_url}/checkout"
    elif ui_mode == "embedded_page":
        params["return_url"] = success
    # For "elements" / "form", the frontend provides returnUrl to confirm().
    try:
        return await stripe.checkout.Session.create_async(**params)
    except stripe.StripeError as e:
        raise StripeClientError(e.user_message or str(e)) from e


async def retrieve_session(session_id: str):
    try:
        return await stripe.checkout.Session.retrieve_async(
            session_id, api_key=settings.stripe_secret_key
        )
    except stripe.StripeError as e:
        raise StripeClientError(e.user_message or str(e)) from e


def parse_event(payload: bytes, signature: str):
    return stripe.Webhook.construct_event(
        payload, signature, settings.stripe_webhook_secret)