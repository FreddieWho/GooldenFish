"""reliability plane tables (spec §9.11, §17.3, §18.7)

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-07-30 16:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb():
    return sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # --- reconciliation_exceptions (§9.11) ---
    op.create_table(
        "reconciliation_exceptions",
        sa.Column("account_id", sa.String(length=32), nullable=False),
        sa.Column("exception_type", sa.String(length=40), nullable=False),
        sa.Column("entity_type", sa.String(length=16), nullable=False),
        sa.Column("entity_id", sa.String(length=32), nullable=False),
        sa.Column("local_state", sa.String(length=32), nullable=True),
        sa.Column("platform_state", sa.String(length=32), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_reconciliation_exceptions_account_id"), "reconciliation_exceptions", ["account_id"]
    )
    op.create_index(
        op.f("ix_reconciliation_exceptions_exception_type"),
        "reconciliation_exceptions",
        ["exception_type"],
    )
    op.create_index(
        op.f("ix_reconciliation_exceptions_entity_id"), "reconciliation_exceptions", ["entity_id"]
    )
    op.create_index(
        op.f("ix_reconciliation_exceptions_resolved"), "reconciliation_exceptions", ["resolved"]
    )

    # --- alert_records (§17.3) ---
    op.create_table(
        "alert_records",
        sa.Column("severity", sa.String(length=4), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("target", sa.String(length=256), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_alert_records_severity"), "alert_records", ["severity"])
    op.create_index(op.f("ix_alert_records_channel"), "alert_records", ["channel"])
    op.create_index(op.f("ix_alert_records_status"), "alert_records", ["status"])

    # --- fault_injections (§18.7) ---
    op.create_table(
        "fault_injections",
        sa.Column("fault_type", sa.String(length=40), nullable=False),
        sa.Column("target", sa.String(length=64), nullable=True),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.String(length=32), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("config_jsonb", _jsonb(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=26), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_fault_injections_fault_type"), "fault_injections", ["fault_type"])
    op.create_index(op.f("ix_fault_injections_account_id"), "fault_injections", ["account_id"])
    op.create_index(op.f("ix_fault_injections_active"), "fault_injections", ["active"])


def downgrade() -> None:
    op.drop_table("fault_injections")
    op.drop_table("alert_records")
    op.drop_table("reconciliation_exceptions")
