"""Automation policy and AI decision models."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Numeric,
    Integer,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin


class AutomationPolicy(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Versioned automation policy per account."""

    __tablename__ = "automation_policies"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False, index=True)
    policy_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", nullable=False, index=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AIDecision(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Structured AI reply decision snapshot (for audit / replay)."""

    __tablename__ = "ai_decisions"

    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), index=True, nullable=True
    )
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    policy_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    input_snapshot_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    output_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    requires_human: Mapped[bool] = mapped_column(default=False, nullable=False)
    action: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="CREATED", nullable=False, index=True)
