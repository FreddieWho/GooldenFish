"""Autonomy Grant model (spec §11.26, §9.15).

Autonomy is configured per (account × capability), not globally. Each grant
records its current level, the proof (evaluation run) and approval that lifted
it, and automatic rollback conditions.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import AutonomyLevel, Capability
from app.core.db_types import jsonb


class AutonomyGrant(Base, ULIDPrimaryKeyMixin):
    """Per-account × capability autonomy level grant (spec §11.26)."""

    __tablename__ = "autonomy_grants"
    __table_args__ = (
        UniqueConstraint("account_id", "capability", name="uq_autonomy_account_capability"),
    )

    account_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    capability: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    current_level: Mapped[str] = mapped_column(
        String(4), default=AutonomyLevel.L0.value, nullable=False, index=True
    )
    scope_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    evaluation_run_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    approval_request_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rollback_conditions_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
