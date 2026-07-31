"""Deployment Candidate model (spec §11.28, §9.18).

Any code/config/adapter/prompt upgrade first forms a candidate that is gated
through static checks → tests → evaluation → approval → canary → promote. The
candidate binds its source, diff, SBOM, evaluation results, security findings,
migration impact, rollback plan, canary scope and approval record.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import DeploymentCandidateState
from app.core.db_types import jsonb


class DeploymentCandidate(Base, ULIDPrimaryKeyMixin):
    """A gated upgrade candidate (spec §11.28)."""

    __tablename__ = "deployment_candidates"

    candidate_type: Mapped[str] = mapped_column(String(16), default="CODE", nullable=False, index=True)
    source_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str] = mapped_column(
        String(16), default=DeploymentCandidateState.CREATED.value, nullable=False, index=True
    )
    diff_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sbom_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    migration_plan_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    rollback_plan_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    evaluation_run_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    security_findings_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    approval_request_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    canary_scope_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
