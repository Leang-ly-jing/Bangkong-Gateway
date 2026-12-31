from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.clients.bakong import BakongClient, BakongError
from app.schemas.bakong import BakongResponse

router = APIRouter(prefix="/api/v1/bakong", tags=["bakong (10 APIs)"])


class Md5(BaseModel):
    md5: str


class Hash(BaseModel):
    hash: str


class ShortHash(BaseModel):
    hash: str = Field(min_length=8, max_length=8)
    amount: float = Field(gt=0)
    currency: Literal["KHR", "USD"]


class Ref(BaseModel):
    ref: str


class Items(BaseModel):
    items: list[str] = Field(min_length=1, max_length=50)


class Qr(BaseModel):
    qr: str


class Account(BaseModel):
    account_id: str


class Renewed(BaseModel):
    renewed: bool


def client(request: Request) -> BakongClient:
    return request.app.state.bakong


async def call(coro):
    try:
        return await coro
    except BakongError as e:
        raise HTTPException(502, str(e))


@router.post("/renew-token", response_model=Renewed)
async def renew_token(c: BakongClient = Depends(client)):
    await call(c.renew_token())
    return Renewed(renewed=True)


@router.post("/deeplink", response_model=BakongResponse)
async def deeplink(b: Qr, c: BakongClient = Depends(client)):
    return await call(c.generate_deeplink(b.qr))


@router.post("/check-md5", response_model=BakongResponse)
async def check_md5(b: Md5, c: BakongClient = Depends(client)):
    return await call(c.check_by_md5(b.md5))


@router.post("/check-hash", response_model=BakongResponse)
async def check_hash(b: Hash, c: BakongClient = Depends(client)):
    return await call(c.check_by_hash(b.hash))


@router.post("/check-short-hash", response_model=BakongResponse)
async def check_short_hash(b: ShortHash, c: BakongClient = Depends(client)):
    return await call(c.check_by_short_hash(b.hash, b.amount, b.currency))


@router.post("/check-account", response_model=BakongResponse)
async def check_account(b: Account, c: BakongClient = Depends(client)):
    return await call(c.check_account(b.account_id))


@router.post("/check-instruction-ref", response_model=BakongResponse)
async def check_instruction_ref(b: Ref, c: BakongClient = Depends(client)):
    return await call(c.check_by_instruction_ref(b.ref))


@router.post("/check-external-ref", response_model=BakongResponse)
async def check_external_ref(b: Ref, c: BakongClient = Depends(client)):
    return await call(c.check_by_external_ref(b.ref))


@router.post("/check-md5-list", response_model=BakongResponse)
async def check_md5_list(b: Items, c: BakongClient = Depends(client)):
    return await call(c.check_by_md5_list(b.items))


@router.post("/check-hash-list", response_model=BakongResponse)
async def check_hash_list(b: Items, c: BakongClient = Depends(client)):
    return await call(c.check_by_hash_list(b.items))