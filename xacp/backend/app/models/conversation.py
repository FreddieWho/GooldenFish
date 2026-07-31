"""Conversation and message models."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Boolean,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import ConversationMode, MessageDirection, MessageSenderType, MessageContentType


class Conversation(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A conversation thread bound to an account/buyer/item/order."""

    __tablename__ = "conversations"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform_conversation_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    buyer_platform_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    item_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)

    mode: Mapped[str] = mapped_column(
        String(20), default=ConversationMode.AI_ACTIVE.value, nullable=False, index=True
    )
    auto_reply_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    human_takeover_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    human_takeover_by: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Message(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A single message within a conversation."""

    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "platform_message_id", name="uq_msg_conv_platform"
        ),
    )

    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform_message_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    direction: Mapped[str] = mapped_column(
        String(10), default=MessageDirection.INBOUND.value, nullable=False, index=True
    )
    sender_type: Mapped[str] = mapped_column(
        String(10), default=MessageSenderType.BUYER.value, nullable=False
    )
    content_type: Mapped[str] = mapped_column(
        String(10), default=MessageContentType.TEXT.value, nullable=False
    )
    content_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False)
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ai_decision_id: Mapped[str | None] = mapped_column(
        ForeignKey("ai_decisions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="RECEIVED", nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
