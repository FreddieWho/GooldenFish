"""Agent Operations Plane models (spec §11.18, §11.19).

Agent Runs execute reproducible, terminable, auditable build/ops tasks in a
sandbox. They are NOT part of the online trading path.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import AgentRunState, AgentStepState
from app.core.db_types import jsonb


class AgentRun(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A single sandboxed agent construction / operations task (spec §11.18)."""

    __tablename__ = "agent_runs"

    task_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    task_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    requested_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    executor_type: Mapped[str] = mapped_column(String(32), default="SANDBOX", nullable=False)
    model_info_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    workspace_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)

    state: Mapped[str] = mapped_column(
        String(24), default=AgentRunState.CREATED.value, nullable=False, index=True
    )
    risk_level: Mapped[str] = mapped_column(String(4), default="R0", nullable=False, index=True)

    resource_limits_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    network_policy_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    evidence_bundle_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)


class AgentStep(Base, ULIDPrimaryKeyMixin):
    """One ordered step inside an agent run (spec §11.19)."""

    __tablename__ = "agent_steps"
    __table_args__ = (UniqueConstraint("agent_run_id", "sequence_no", name="uq_agent_step_seq"),)

    agent_run_id: Mapped[str] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    step_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    state: Mapped[str] = mapped_column(
        String(16), default=AgentStepState.PENDING.value, nullable=False, index=True
    )
    tool_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    input_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    output_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
