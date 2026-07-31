"""Raw platform event model."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base
from app.core.constants import EventStatus


class RawPlatformEvent(Base):
    """Persisted raw event from platform/adapter (event-first design)."""

    __tablename__ = "raw_platform_events"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "adapter_instance_id",
            "platform_event_id",
            name="uq_raw_event_account_adapter_platform",
        ),
    )

    id: Mapped[str] = mapped_column(String(26), primary_key=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    adapter_instance_id: Mapped[str | None] = mapped_column(
        ForeignKey("adapter_instances.id", ondelete="SET NULL"), index=True, nullable=True
    )
    platform_event_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    event_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    item_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)

    payload_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    parser_version: Mapped[str | None] = mapped_column(String(20), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), default=EventStatus.RECEIVED.value, nullable=False, index=True
    )
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
