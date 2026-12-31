import asyncio
from datetime import date

import httpx

from app.schemas.bakong import BakongResponse


class BakongError(Exception):
    pass


class BakongClient:
    DAILY_LIMIT = 100

    def __init__(self, base_url: str, token: str, email: str,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(base_url=base_url, timeout=10.0,
                                       transport=transport)
        self._token = token
        self._email = email
        self._lock = asyncio.Lock()
        self._day, self._used = date.today(), 0

    async def aclose(self):
        await self._http.aclose()

    async def _send(self, path: str, body) -> httpx.Response:
        if self._day != date.today():
            self._day, self._used = date.today(), 0
        if self._used >= self.DAILY_LIMIT:
            raise BakongError("daily request limit reached")
        self._used += 1
        try:
            return await self._http.post(
                path, json=body,
                headers={"Authorization": f"Bearer {self._token}"})
        except httpx.HTTPError as e:
            raise BakongError(f"network error: {e!r}") from e

    @staticmethod
    def _parse(res: httpx.Response) -> BakongResponse:
        if res.is_error:
            detail = ""
            try:
                msg = res.json().get("responseMessage")
                if msg:
                    detail = f": {msg}"
            except ValueError:
                pass
            raise BakongError(f"HTTP {res.status_code}{detail}")
        try:
            return BakongResponse.model_validate(res.json())
        except ValueError as e:
            raise BakongError("invalid response") from e

    async def _post(self, path: str, body) -> BakongResponse:
        used_token = self._token
        res = await self._send(path, body)
        if res.status_code == 401:
            async with self._lock:
                if self._token == used_token:
                    await self.renew_token()
            res = await self._send(path, body)  # retry once
        return self._parse(res)

    # 1
    async def renew_token(self) -> None:
        res = self._parse(await self._send("/v1/renew_token",
                                           {"email": self._email}))
        if res.responseCode != 0:
            raise BakongError("token renewal failed")
        self._token = res.data["token"]

    # 2
    async def generate_deeplink(self, qr: str, source_info: dict | None = None):
        body = {"qr": qr}
        if source_info:
            body["sourceInfo"] = source_info
        return await self._post("/v1/generate_deeplink_by_qr", body)

    # 3
    async def check_by_md5(self, md5: str):
        return await self._post("/v1/check_transaction_by_md5", {"md5": md5})

    # 4
    async def check_by_hash(self, tx_hash: str):
        return await self._post("/v1/check_transaction_by_hash", {"hash": tx_hash})

    # 5
    async def check_by_short_hash(self, short: str, amount: float, currency: str):
        return await self._post(
            "/v1/check_transaction_by_short_hash",
            {"hash": short, "amount": amount, "currency": currency})

    # 6
    async def check_account(self, account_id: str):
        return await self._post("/v1/check_bakong_account",
                                {"accountId": account_id})

    # 7
    async def check_by_instruction_ref(self, ref: str):
        return await self._post("/v1/check_transaction_by_instruction_ref",
                                {"instructionRef": ref})

    # 8
    async def check_by_external_ref(self, ref: str):
        return await self._post("/v1/check_transaction_by_external_ref",
                                {"externalRef": ref})

    # 9
    async def check_by_md5_list(self, md5s: list[str]):
        return await self._post("/v1/check_transaction_by_md5_list", md5s[:50])

    # 10
    async def check_by_hash_list(self, hashes: list[str]):
        return await self._post("/v1/check_transaction_by_hash_list", hashes[:50])
