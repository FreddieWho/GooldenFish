"""Approval request model (spec §11.22).

High-risk approvals must carry an explicit expiry and scope (§16.4).
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, ULIDPrimaryKeyMixin
from app.core.constants import ApprovalStatus
from app.core.db_types import jsonb


class ApprovalRequest(Base, ULIDPrimaryKeyMixin):
    """Human approval gate for risky tool calls / deployments / upgrades."""

    __tablename__ = "approval_requests"

    request_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    risk_class: Mapped[str] = mapped_column(String(4), nullable=False, index=True)
    resource_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    requested_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    requested_action_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    evidence_refs_jsonb: Mapped[list | None] = mapped_column(jsonb(), nullable=True)

    status: Mapped[str] = mapped_column(
        String(16), default=ApprovalStatus.PENDING.value, nullable=False, index=True
    )
    required_approvals: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    approved_by_jsonb: Mapped[list | None] = mapped_column(jsonb(), nullable=True)
    rejected_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
