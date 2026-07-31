"""Incident model for the exception center."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import IncidentSeverity, IncidentStatus


class Incident(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """An incident / exception tracked in the exception center."""

    __tablename__ = "incidents"

    severity: Mapped[str] = mapped_column(
        String(2), default=IncidentSeverity.P2.value, nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    account_id: Mapped[str | None] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="SET NULL"), index=True, nullable=True
    )
    conversation_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    item_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), default=IncidentStatus.OPEN.value, nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    details_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(50), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
