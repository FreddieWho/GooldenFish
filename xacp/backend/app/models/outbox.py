"""Outbox action model for reliable external writes."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import OutboxState


class OutboxAction(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Outbox for external write operations (send message, publish, deliver)."""

    __tablename__ = "outbox_actions"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    payload_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False)
    state: Mapped[str] = mapped_column(
        String(20), default=OutboxState.PENDING.value, nullable=False, index=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
