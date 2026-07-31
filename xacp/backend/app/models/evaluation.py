"""Evaluation Registry models (spec §11.23, §11.24).

Evaluation Suites are versioned, replayable test assets; Evaluation Runs execute
a suite against a target and record results. A single HARD_FAIL blocks exit from
Shadow Mode — the run summary never averages hard failures away.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import EvaluationRunState, EvaluationSuiteStatus
from app.core.db_types import jsonb


class EvaluationSuite(Base, ULIDPrimaryKeyMixin):
    """A versioned, replayable set of evaluation cases (spec §11.23)."""

    __tablename__ = "evaluation_suites"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_eval_suite_name_version"),
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    scope: Mapped[str] = mapped_column(String(64), default="reply", nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cases_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    hard_failure_policy_jsonb: Mapped[dict] = mapped_column(
        jsonb(), nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(
        String(16), default=EvaluationSuiteStatus.DRAFT.value, nullable=False, index=True
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvaluationRun(Base, ULIDPrimaryKeyMixin):
    """A single execution of an evaluation suite against a target (spec §11.24)."""

    __tablename__ = "evaluation_runs"

    suite_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_suites.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    target_versions_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    mode: Mapped[str] = mapped_column(String(16), default="SHADOW", nullable=False)
    input_dataset_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    state: Mapped[str] = mapped_column(
        String(16), default=EvaluationRunState.CREATED.value, nullable=False, index=True
    )
    summary_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    hard_fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    soft_fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    infra_fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_bundle_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
