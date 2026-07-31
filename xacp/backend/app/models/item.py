"""Item and item operation models."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Boolean,
    Numeric,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import ItemStatus


class Item(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A Xianyu item (local mirror of platform item + test drafts)."""

    __tablename__ = "items"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform_item_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    local_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), default=ItemStatus.DRAFT.value, nullable=False, index=True
    )
    is_test_item: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    raw_snapshot_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ItemOperation(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Audit trail for item write operations (publish/update/unpublish)."""

    __tablename__ = "item_operations"
    __table_args__ = (
        UniqueConstraint("item_id", "idempotency_key", name="uq_itemop_item_idem"),
    )

    item_id: Mapped[str] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), index=True, nullable=False
    )
    operation_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    response_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False, index=True)
    initiated_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
