"""agent operations plane tables (spec §11.18-§11.22, §11.27)

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-07-30 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text
from sqlalchemy.dialects import postgresql

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=Text()), "postgresql")


def upgrade() -> None:
    # --- agent_runs (§11.18) ---
    op.create_table(
        "agent_runs",
        sa.Column("task_type", sa.String(length=64), nullable=False),
        sa.Column("task_version", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.String(length=64), nullable=True),
        sa.Column("executor_type", sa.String(length=32), nullable=False),
        sa.Column("model_info_jsonb", _jsonb(), nullable=True),
        sa.Column("workspace_ref", sa.String(length=512), nullable=True),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("risk_level", sa.String(length=4), nullable=False),
        sa.Column("resource_limits_jsonb", _jsonb(), nullable=True),
        sa.Column("network_policy_jsonb", _jsonb(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.String(length=1000), nullable=True),
        sa.Column("evidence_bundle_id", sa.String(length=32), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_runs_task_type"), "agent_runs", ["task_type"])
    op.create_index(op.f("ix_agent_runs_state"), "agent_runs", ["state"])
    op.create_index(op.f("ix_agent_runs_risk_level"), "agent_runs", ["risk_level"])
    op.create_index(op.f("ix_agent_runs_evidence_bundle_id"), "agent_runs", ["evidence_bundle_id"])

    # --- agent_steps (§11.19) ---
    op.create_table(
        "agent_steps",
        sa.Column("agent_run_id", sa.String(length=26), nullable=False),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("step_type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("tool_id", sa.String(length=128), nullable=True),
        sa.Column("input_jsonb", _jsonb(), nullable=True),
        sa.Column("output_jsonb", _jsonb(), nullable=True),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_run_id", "sequence_no", name="uq_agent_step_seq"),
    )
    op.create_index(op.f("ix_agent_steps_agent_run_id"), "agent_steps", ["agent_run_id"])
    op.create_index(op.f("ix_agent_steps_state"), "agent_steps", ["state"])

    # --- tool_registry (§11.20) ---
    op.create_table(
        "tool_registry",
        sa.Column("tool_id", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("risk_class", sa.String(length=4), nullable=False),
        sa.Column("side_effect", sa.Boolean(), nullable=False),
        sa.Column("idempotency_required", sa.Boolean(), nullable=False),
        sa.Column("allowed_autonomy_levels_jsonb", _jsonb(), nullable=True),
        sa.Column("approval_policy_jsonb", _jsonb(), nullable=True),
        sa.Column("input_schema_jsonb", _jsonb(), nullable=True),
        sa.Column("output_schema_jsonb", _jsonb(), nullable=True),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tool_id", "version", name="uq_tool_id_version"),
    )
    op.create_index(op.f("ix_tool_registry_tool_id"), "tool_registry", ["tool_id"])
    op.create_index(op.f("ix_tool_registry_risk_class"), "tool_registry", ["risk_class"])
    op.create_index(op.f("ix_tool_registry_enabled"), "tool_registry", ["enabled"])

    # --- tool_invocations (§11.21) ---
    op.create_table(
        "tool_invocations",
        sa.Column("tool_registry_id", sa.String(length=26), nullable=False),
        sa.Column("agent_run_id", sa.String(length=26), nullable=True),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column("account_id", sa.String(length=32), nullable=True),
        sa.Column("approval_request_id", sa.String(length=32), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column("input_jsonb", _jsonb(), nullable=True),
        sa.Column("output_jsonb", _jsonb(), nullable=True),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("risk_decision_jsonb", _jsonb(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.ForeignKeyConstraint(["tool_registry_id"], ["tool_registry.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("tool_registry_id", "agent_run_id", "account_id", "approval_request_id",
                "idempotency_key", "state"):
        op.create_index(op.f(f"ix_tool_invocations_{col}"), "tool_invocations", [col])

    # --- approval_requests (§11.22) ---
    op.create_table(
        "approval_requests",
        sa.Column("request_type", sa.String(length=48), nullable=False),
        sa.Column("risk_class", sa.String(length=4), nullable=False),
        sa.Column("resource_type", sa.String(length=48), nullable=True),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("requested_by", sa.String(length=64), nullable=True),
        sa.Column("requested_action_jsonb", _jsonb(), nullable=True),
        sa.Column("evidence_refs_jsonb", _jsonb(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("required_approvals", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_jsonb", _jsonb(), nullable=True),
        sa.Column("rejected_by", sa.String(length=64), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("request_type", "risk_class", "resource_id", "status", "created_at"):
        op.create_index(op.f(f"ix_approval_requests_{col}"), "approval_requests", [col])

    # --- evidence_bundles (§11.27) ---
    op.create_table(
        "evidence_bundles",
        sa.Column("storage_ref", sa.String(length=512), nullable=False),
        sa.Column("manifest_hash", sa.String(length=128), nullable=True),
        sa.Column("completeness_status", sa.String(length=16), nullable=False),
        sa.Column("sensitive_data_scan_status", sa.String(length=16), nullable=False),
        sa.Column("attestation_jsonb", _jsonb(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("manifest_hash", "completeness_status", "sensitive_data_scan_status", "created_at"):
        op.create_index(op.f(f"ix_evidence_bundles_{col}"), "evidence_bundles", [col])


def downgrade() -> None:
    op.drop_table("evidence_bundles")
    op.drop_table("approval_requests")
    op.drop_table("tool_invocations")
    op.drop_table("tool_registry")
    op.drop_table("agent_steps")
    op.drop_table("agent_runs")
