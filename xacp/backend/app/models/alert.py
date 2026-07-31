"""Alert record model (spec §17.3).

MVP alerting fans out to at least one external channel (WeChat / DingTalk /
Telegram / email). P0/P1 alerts MUST leave the Xianyu platform, so the channel
kind is recorded and off-platform channels are enforced for high severity.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, ULIDPrimaryKeyMixin


class AlertRecord(Base, ULIDPrimaryKeyMixin):
    """An alert dispatched through a channel (spec §17.3)."""

    __tablename__ = "alert_records"

    severity: Mapped[str] = mapped_column(String(4), nullable=False, index=True)  # P0..P4
    channel: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # WECHAT/DINGTALK/...
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    target: Mapped[str | None] = mapped_column(String(256), nullable=True)  # recipient
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
