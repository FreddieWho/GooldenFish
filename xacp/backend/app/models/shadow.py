"""Shadow Execution model (spec §11.25, §9.16).

Shadow actions capture a proposed (hypothetical) action on real or synthetic
input, the eventual human action, and the comparison between them. They must
never produce platform side-effects.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import PotentialLossLevel, ShadowType
from app.core.db_types import jsonb


class ShadowAction(Base, ULIDPrimaryKeyMixin):
    """One shadow (no side-effect) proposal + its comparison (spec §11.25)."""

    __tablename__ = "shadow_actions"

    shadow_type: Mapped[str] = mapped_column(
        String(32), default=ShadowType.REPLY_SHADOW.value, nullable=False, index=True
    )
    account_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    item_id: Mapped[str | None] = mapped_column(String(32), nullable=True)

    facts_snapshot_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    proposed_action_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    policy_result_jsonb: Mapped[dict] = mapped_column(jsonb(), nullable=False, default=dict)
    human_actual_action_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    final_outcome_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    comparison_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)

    potential_loss_level: Mapped[str] = mapped_column(
        String(16), default=PotentialLossLevel.NONE.value, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
