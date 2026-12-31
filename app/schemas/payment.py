from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class PaymentRequest(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    method: Literal["BAKONG", "STRIPE"]
    ui_mode: Literal["hosted_page", "embedded_page", "form", "elements"] = "elements"


class PaymentResponse(BaseModel):
    payment_id: int
    order_id: str
    amount: Decimal
    currency: str
    method: str
    status: str
    qr_url: str | None = None
    expires_at_ms: int | None = None
    client_secret: str | None = None
    checkout_url: str | None = None


class StatusResponse(BaseModel):
    payment_id: int
    order_id: str
    amount: Decimal
    currency: str
    method: str
    status: str
    transaction_ref: str | None


class PaymentConfigResponse(BaseModel):
    stripe_publishable_key: str


class WebhookResponse(BaseModel):
    received: bool
