"""Circuit breaker model."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import CircuitScope, CircuitState


class CircuitBreaker(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Circuit breaker state for GLOBAL / ACCOUNT / CAPABILITY scope."""

    __tablename__ = "circuit_breakers"

    scope_type: Mapped[str] = mapped_column(
        String(20), default=CircuitScope.ACCOUNT.value, nullable=False, index=True
    )
    scope_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    capability: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)

    state: Mapped[str] = mapped_column(
        String(20), default=CircuitState.CLOSED.value, nullable=False, index=True
    )
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    half_open_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    evidence_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
