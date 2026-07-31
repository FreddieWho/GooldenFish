"""Tool Registry and invocation models (spec §11.20, §11.21).

Every tool callable by humans, agents, MCP, skills, CLI or internal automation
shares this single registry. The gateway re-checks permissions at execution
time and never trusts the agent's planning-phase judgement.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import ApprovalPolicy, RiskClass, ToolInvocationState
from app.core.db_types import jsonb


class ToolRegistry(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Versioned tool definition with risk class and approval policy (§11.20)."""

    __tablename__ = "tool_registry"
    __table_args__ = (UniqueConstraint("tool_id", "version", name="uq_tool_id_version"),)

    tool_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    risk_class: Mapped[str] = mapped_column(
        String(4), default=RiskClass.R0.value, nullable=False, index=True
    )
    side_effect: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    idempotency_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    allowed_autonomy_levels_jsonb: Mapped[list | None] = mapped_column(jsonb(), nullable=True)
    approval_policy_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    input_schema_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    output_schema_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)

    timeout_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)


class ToolInvocation(Base, ULIDPrimaryKeyMixin):
    """A single gated tool call (§11.21)."""

    __tablename__ = "tool_invocations"

    tool_registry_id: Mapped[str] = mapped_column(
        ForeignKey("tool_registry.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    agent_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), index=True, nullable=True
    )
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    approval_request_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)

    input_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    output_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    state: Mapped[str] = mapped_column(
        String(24), default=ToolInvocationState.REQUESTED.value, nullable=False, index=True
    )
    risk_decision_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# re-exported for convenience
DEFAULT_APPROVAL_POLICY = ApprovalPolicy.AUTO.value
