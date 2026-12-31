import hashlib
import time
from decimal import Decimal
from pathlib import Path

import qrcode

from app.services.khqr.tlv import crc, tlv

CURRENCY = {"USD": "840", "KHR": "116"}


def generate(*, account_id: str, currency: str, amount: Decimal,
             merchant_name: str, merchant_city: str, bill_number: str,
             ttl_seconds: int) -> tuple[str, int]:
    """returns (qr_string, expires_at_ms)"""
    if currency == "KHR" and amount != int(amount):
        raise ValueError("KHR amount must be a whole number")
    if len(merchant_name) > 25 or len(merchant_city) > 15:
        raise ValueError("merchant name <= 25, city <= 15")
    value = f"{int(amount)}" if currency == "KHR" else f"{amount:.2f}"
    created = int(time.time() * 1000)
    expires = created + ttl_seconds * 1000
    safe_bill_number = bill_number.replace("-", "")[:25]
    text = (
        tlv("00", "01")
        + tlv("01", "12")                       # dynamic QR
        + tlv("29", tlv("00", account_id))
        + tlv("52", "5999")
        + tlv("53", CURRENCY[currency])
        + tlv("54", value)
        + tlv("58", "KH")
        + tlv("59", merchant_name)
        + tlv("60", merchant_city)
        + tlv("62", tlv("01", safe_bill_number))  # bill number <= 25 chars
        + tlv("99", tlv("00", str(created)) + tlv("01", str(expires)))
        + "6304"
    )
    return text + crc(text), expires


def md5(qr: str) -> str:
    return hashlib.md5(qr.encode("utf-8")).hexdigest()


def to_png(qr: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    qrcode.make(qr).save(path)
