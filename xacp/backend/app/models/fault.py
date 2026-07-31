"""Fault injection model (spec §18.7).

Faults are flags an operator (or test harness) activates to simulate adapter
death, worker death, DB outage, LLM timeout, clock skew, agent timeout, etc.
Active faults are consulted by a gate before sensitive operations so the system
can behave as if the fault were real. Faults auto-expire via ``expires_at``.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, ULIDPrimaryKeyMixin
from app.core.constants import FaultType
from app.core.db_types import jsonb


class FaultInjection(Base, ULIDPrimaryKeyMixin):
    """One active (or revoked) fault-injection flag (spec §18.7)."""

    __tablename__ = "fault_injections"

    fault_type: Mapped[str] = mapped_column(
        String(40), default=FaultType.KILL_ADAPTER.value, nullable=False, index=True
    )
    target: Mapped[str | None] = mapped_column(String(64), nullable=True)  # adapter/worker/account
    scope: Mapped[str] = mapped_column(String(16), default="GLOBAL", nullable=False)  # GLOBAL/ACCOUNT
    account_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    config_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
