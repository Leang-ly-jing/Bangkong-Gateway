import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.auth import JwksVerifier
from app.clients.bakong import BakongClient
from app.clients.order_client import OrderClient
from app.config import settings
from app.db import Base, engine
from app.routers import bakong_api, payments
from app.services.poller import poll


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    bakong = BakongClient(
        settings.bakong_base_url, settings.bakong_token, settings.bakong_email
    )
    orders = OrderClient(settings.order_service_url, settings.internal_secret)
    jwks = JwksVerifier(settings.jwks_url, settings.jwt_issuer)
    app.state.wake = asyncio.Event()
    app.state.bakong = bakong
    app.state.orders = orders
    app.state.jwks = jwks
    task = asyncio.create_task(poll(bakong, orders, app.state.wake))
    yield
    task.cancel()
    await bakong.aclose()
    await orders.aclose()
    await jwks.aclose()


app = FastAPI(title="Payment Service", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount(
    "/web",
    StaticFiles(directory=Path(__file__).parent.parent / "static", html=True),
    name="web",
)
app.include_router(payments.router)
app.include_router(bakong_api.router)
