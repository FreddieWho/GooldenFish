"""Order and order state history models."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Numeric,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import OrderState, ActorType


class Order(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A Xianyu order (local mirror of platform order)."""

    __tablename__ = "orders"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform_order_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    platform_item_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    buyer_platform_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)

    state: Mapped[str] = mapped_column(
        String(20), default=OrderState.DISCOVERED.value, nullable=False, index=True
    )
    platform_state: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    amount: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="CNY", nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refund_state: Mapped[str | None] = mapped_column(String(30), index=True, nullable=True)

    raw_snapshot_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OrderStateHistory(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Immutable record of order state transitions."""

    __tablename__ = "order_state_history"

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    from_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_state: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    actor_type: Mapped[str] = mapped_column(
        String(20), default=ActorType.SYSTEM.value, nullable=False
    )


class OrderOperation(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Audit trail for order write operations (confirm delivery / refund / cancel)."""

    __tablename__ = "order_operations"
    __table_args__ = (
        UniqueConstraint("order_id", "idempotency_key", name="uq_orderop_order_idem"),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    operation_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    response_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False, index=True)
    initiated_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
