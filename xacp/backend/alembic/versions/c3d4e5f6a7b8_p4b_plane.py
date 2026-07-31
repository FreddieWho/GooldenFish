"""p4b plane tables (spec §11.23-§11.26, §11.28)

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-07-30 14:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # --- evaluation_suites (§11.23) ---
    op.create_table(
        "evaluation_suites",
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cases_jsonb", _jsonb(), nullable=False),
        sa.Column("hard_failure_policy_jsonb", _jsonb(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "version", name="uq_eval_suite_name_version"),
    )
    op.create_index(op.f("ix_evaluation_suites_name"), "evaluation_suites", ["name"])
    op.create_index(op.f("ix_evaluation_suites_scope"), "evaluation_suites", ["scope"])
    op.create_index(op.f("ix_evaluation_suites_status"), "evaluation_suites", ["status"])

    # --- evaluation_runs (§11.24) ---
    op.create_table(
        "evaluation_runs",
        sa.Column("suite_id", sa.String(length=26), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_versions_jsonb", _jsonb(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("input_dataset_ref", sa.String(length=512), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("summary_jsonb", _jsonb(), nullable=False),
        sa.Column("hard_fail_count", sa.Integer(), nullable=False),
        sa.Column("soft_fail_count", sa.Integer(), nullable=False),
        sa.Column("infra_fail_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_bundle_id", sa.String(length=32), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.ForeignKeyConstraint(["suite_id"], ["evaluation_suites.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_evaluation_runs_suite_id"), "evaluation_runs", ["suite_id"])
    op.create_index(op.f("ix_evaluation_runs_target_type"), "evaluation_runs", ["target_type"])
    op.create_index(op.f("ix_evaluation_runs_state"), "evaluation_runs", ["state"])
    op.create_index(op.f("ix_evaluation_runs_evidence_bundle_id"), "evaluation_runs", ["evidence_bundle_id"])

    # --- shadow_actions (§11.25) ---
    op.create_table(
        "shadow_actions",
        sa.Column("shadow_type", sa.String(length=32), nullable=False),
        sa.Column("account_id", sa.String(length=32), nullable=True),
        sa.Column("source_event_id", sa.String(length=32), nullable=True),
        sa.Column("conversation_id", sa.String(length=32), nullable=True),
        sa.Column("order_id", sa.String(length=32), nullable=True),
        sa.Column("item_id", sa.String(length=32), nullable=True),
        sa.Column("facts_snapshot_jsonb", _jsonb(), nullable=False),
        sa.Column("proposed_action_jsonb", _jsonb(), nullable=False),
        sa.Column("policy_result_jsonb", _jsonb(), nullable=False),
        sa.Column("human_actual_action_jsonb", _jsonb(), nullable=True),
        sa.Column("final_outcome_jsonb", _jsonb(), nullable=True),
        sa.Column("comparison_jsonb", _jsonb(), nullable=True),
        sa.Column("potential_loss_level", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("shadow_type", "account_id", "source_event_id", "conversation_id",
                "potential_loss_level"):
        op.create_index(op.f(f"ix_shadow_actions_{col}"), "shadow_actions", [col])

    # --- autonomy_grants (§11.26) ---
    op.create_table(
        "autonomy_grants",
        sa.Column("account_id", sa.String(length=32), nullable=False),
        sa.Column("capability", sa.String(length=32), nullable=False),
        sa.Column("current_level", sa.String(length=4), nullable=False),
        sa.Column("scope_jsonb", _jsonb(), nullable=False),
        sa.Column("evaluation_run_id", sa.String(length=32), nullable=True),
        sa.Column("approval_request_id", sa.String(length=32), nullable=True),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rollback_conditions_jsonb", _jsonb(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "capability", name="uq_autonomy_account_capability"),
    )
    op.create_index(op.f("ix_autonomy_grants_account_id"), "autonomy_grants", ["account_id"])
    op.create_index(op.f("ix_autonomy_grants_capability"), "autonomy_grants", ["capability"])
    op.create_index(op.f("ix_autonomy_grants_current_level"), "autonomy_grants", ["current_level"])
    op.create_index(op.f("ix_autonomy_grants_evaluation_run_id"), "autonomy_grants", ["evaluation_run_id"])
    op.create_index(op.f("ix_autonomy_grants_approval_request_id"), "autonomy_grants", ["approval_request_id"])

    # --- deployment_candidates (§11.28) ---
    op.create_table(
        "deployment_candidates",
        sa.Column("candidate_type", sa.String(length=16), nullable=False),
        sa.Column("source_ref", sa.String(length=512), nullable=True),
        sa.Column("source_commit", sa.String(length=64), nullable=True),
        sa.Column("version", sa.String(length=64), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("diff_ref", sa.String(length=512), nullable=True),
        sa.Column("sbom_ref", sa.String(length=512), nullable=True),
        sa.Column("migration_plan_ref", sa.String(length=512), nullable=True),
        sa.Column("rollback_plan_ref", sa.String(length=512), nullable=True),
        sa.Column("evaluation_run_id", sa.String(length=32), nullable=True),
        sa.Column("security_findings_jsonb", _jsonb(), nullable=False),
        sa.Column("approval_request_id", sa.String(length=32), nullable=True),
        sa.Column("canary_scope_jsonb", _jsonb(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rolled_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_deployment_candidates_candidate_type"), "deployment_candidates", ["candidate_type"])
    op.create_index(op.f("ix_deployment_candidates_state"), "deployment_candidates", ["state"])
    op.create_index(op.f("ix_deployment_candidates_evaluation_run_id"), "deployment_candidates", ["evaluation_run_id"])
    op.create_index(op.f("ix_deployment_candidates_approval_request_id"), "deployment_candidates", ["approval_request_id"])


def downgrade() -> None:
    op.drop_table("deployment_candidates")
    op.drop_table("autonomy_grants")
    op.drop_table("shadow_actions")
    op.drop_table("evaluation_runs")
    op.drop_table("evaluation_suites")
