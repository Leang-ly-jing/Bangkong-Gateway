from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Numeric, String, Text, func
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import settings

engine = create_async_engine(settings.database_url)
Session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(String(64), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")
    order_synced: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    qr: Mapped[str | None] = mapped_column(Text)
    md5: Mapped[str | None] = mapped_column(String(32), unique=True)
    transaction_ref: Mapped[str | None] = mapped_column(String(128), unique=True)
    expires_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
