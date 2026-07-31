"""Test fulfillment model."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import FulfillmentState


class TestFulfillment(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Test content delivery record (idempotent by order_id + version)."""

    __tablename__ = "test_fulfillments"
    __table_args__ = (
        UniqueConstraint(
            "order_id", "fulfillment_version", name="uq_fulfillment_order_version"
        ),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    fulfillment_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    content_encrypted: Mapped[str | None] = mapped_column(String(4096), nullable=True)

    state: Mapped[str] = mapped_column(
        String(20), default=FulfillmentState.NOT_ELIGIBLE.value, nullable=False, index=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    platform_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reserved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
