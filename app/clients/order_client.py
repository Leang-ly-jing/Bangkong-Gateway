from dataclasses import dataclass
from decimal import Decimal

import httpx


class OrderServiceError(Exception):
    pass


class OrderNotFoundError(OrderServiceError):
    pass


class OrderConflictError(OrderServiceError):
    pass


@dataclass(slots=True)
class OrderInfo:
    order_id: str
    order_tracking_id: str
    price: Decimal
    currency: str
    status: str


class OrderClient:
    def __init__(
        self,
        base_url: str,
        internal_secret: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=10.0, transport=transport
        )
        self._internal_secret = internal_secret

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self, bearer_token: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._internal_secret:
            headers["X-Internal-Secret"] = self._internal_secret
        if bearer_token:
            headers["Authorization"] = f"Bearer {bearer_token}"
        return headers

    async def get_order(
        self, order_id: str, bearer_token: str | None = None
    ) -> OrderInfo:
        try:
            res = await self._http.get(
                f"/api/orders/{order_id}", headers=self._headers(bearer_token)
            )
        except httpx.HTTPError as e:
            raise OrderServiceError(f"order-service unreachable: {e!r}") from e

        if res.status_code == 404:
            raise OrderNotFoundError("order not found")
        if res.is_error:
            raise OrderServiceError(f"order-service HTTP {res.status_code}")

        try:
            data = res.json()
            price = Decimal(str(data["price"])).quantize(Decimal("0.01"))
            canonical_id = str(data["orderId"])
            tracking_id = str(data.get("orderTrackingId") or canonical_id)
            currency = (data.get("currency") or "USD").upper()
            order_status = str(data["orderStatus"]).upper()
        except (ValueError, KeyError, TypeError) as e:
            raise OrderServiceError("invalid order response") from e

        return OrderInfo(
            order_id=canonical_id,
            order_tracking_id=tracking_id,
            price=price,
            currency=currency,
            status=order_status,
        )

    async def mark_order_paid(
        self,
        order_id: str,
        payment_id: int,
        method: str,
        transaction_ref: str | None,
    ) -> None:
        payload = {
            "payment_id": payment_id,
            "method": method,
            "transaction_ref": transaction_ref,
        }
        try:
            res = await self._http.patch(
                f"/api/orders/{order_id}/pay",
                json=payload,
                headers=self._headers(),
            )
        except httpx.HTTPError as e:
            raise OrderServiceError(f"order-service unreachable: {e!r}") from e

        if res.status_code == 404:
            raise OrderNotFoundError("order not found")
        if res.status_code == 409:
            raise OrderConflictError("order cannot be marked paid")
        if res.is_error:
            raise OrderServiceError(f"order-service HTTP {res.status_code}")
