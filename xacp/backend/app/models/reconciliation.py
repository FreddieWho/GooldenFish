"""Reconciliation exception model (spec §9.11, pragmatic extension).

The spec lists reconciliation exception types but no §11 table. We persist
detected exceptions so the dashboard can show ``order_status_conflicts_total``
and ``paid_not_fulfilled_total`` (spec §17.1). ``FULFILLED_WITHOUT_PAID`` is the
highest-priority case and must trip a P0 incident + global fulfillment breaker.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, ULIDPrimaryKeyMixin
from app.core.constants import ReconciliationExceptionType


class ReconciliationException(Base, ULIDPrimaryKeyMixin):
    """One detected divergence between local and platform state (spec §9.11)."""

    __tablename__ = "reconciliation_exceptions"

    account_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    exception_type: Mapped[str] = mapped_column(
        String(40), default=ReconciliationExceptionType.STATUS_MISMATCH.value, nullable=False, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(16), nullable=False)  # ORDER/ITEM/MESSAGE
    entity_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    local_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    platform_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
