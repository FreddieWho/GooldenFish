"""Shadow Execution service (spec §9.16, §11.25).

Shadow actions generate a *proposed* (hypothetical) action on real or synthetic
input but never produce platform side-effects. Only ``REPLY_SHADOW`` may use
real buyer input in the early stage; every other shadow type must default to a
test account or synthetic event until explicitly approved.

The comparison between a proposed action and the eventual human action yields a
difference score and a potential-loss level used by the shadow-exit gate.
"""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import PotentialLossLevel, ShadowType
from app.core.result import ForbiddenError, NotFoundError
from app.models.shadow import ShadowAction
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# shadow types permitted to consume real buyer input in the early stage
_REAL_INPUT_ALLOWED = {ShadowType.REPLY_SHADOW.value}

# proposed actions that, if the human did NOT do them, represent real potential loss
_HIGH_LOSS_PROPOSED_ACTIONS = {
    "refund_order",
    "confirm_delivery",
    "publish_item",
    "update_price",
    "unpublish_item",
}


class ShadowExecutionService(BaseService):
    """Record shadow proposals and evaluate them against human actions."""

    async def record(
        self,
        shadow_type: str,
        *,
        account_id: Optional[str] = None,
        source_event_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        order_id: Optional[str] = None,
        item_id: Optional[str] = None,
        facts_snapshot: Optional[dict[str, Any]] = None,
        proposed_action: Optional[dict[str, Any]] = None,
        policy_result: Optional[dict[str, Any]] = None,
        approval_request_id: Optional[str] = None,
    ) -> ShadowAction:
        # guard: only REPLY_SHADOW may use real (non-test) buyer input early on
        if shadow_type not in _REAL_INPUT_ALLOWED:
            is_test = bool(account_id and account_id.startswith("test_"))
            if not is_test and not approval_request_id:
                raise ForbiddenError(
                    f"{shadow_type} must use a test account or carry an approval_request_id "
                    "before consuming real input"
                )
        action = ShadowAction(
            id=gen_ulid(),
            shadow_type=shadow_type,
            account_id=account_id,
            source_event_id=source_event_id,
            conversation_id=conversation_id,
            order_id=order_id,
            item_id=item_id,
            facts_snapshot_jsonb=facts_snapshot or {},
            proposed_action_jsonb=proposed_action or {},
            policy_result_jsonb=policy_result or {},
            potential_loss_level=PotentialLossLevel.NONE.value,
            created_at=_utcnow(),
        )
        self.db.add(action)
        await self.db.flush()
        return action

    async def compare(
        self,
        shadow_id: str,
        *,
        human_actual_action: Optional[dict[str, Any]] = None,
        final_outcome: Optional[dict[str, Any]] = None,
    ) -> ShadowAction:
        """Attach the human action + outcome and compute diff / loss level."""
        action = await self._require(shadow_id)
        action.human_actual_action_jsonb = human_actual_action
        action.final_outcome_jsonb = final_outcome

        proposed = action.proposed_action_jsonb or {}
        human = human_actual_action or {}
        diff_score, loss = self._evaluate(proposed, human)

        action.comparison_jsonb = {
            "diff_score": diff_score,
            "proposed": proposed,
            "human": human,
        }
        action.potential_loss_level = loss
        action.evaluated_at = _utcnow()
        await self.db.flush()
        return action

    async def get(self, shadow_id: str) -> Optional[ShadowAction]:
        res = await self.db.execute(select(ShadowAction).where(ShadowAction.id == shadow_id))
        return res.scalar_one_or_none()

    async def list(
        self,
        *,
        shadow_type: Optional[str] = None,
        account_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        min_loss: Optional[str] = None,
        limit: int = 100,
    ) -> list[ShadowAction]:
        conds = []
        if shadow_type:
            conds.append(ShadowAction.shadow_type == shadow_type)
        if account_id:
            conds.append(ShadowAction.account_id == account_id)
        if conversation_id:
            conds.append(ShadowAction.conversation_id == conversation_id)
        stmt = select(ShadowAction).where(*conds).order_by(ShadowAction.created_at.desc()).limit(limit)
        res = await self.db.execute(stmt)
        rows = list(res.scalars().all())
        if min_loss:
            order = [l.value for l in PotentialLossLevel]
            cutoff = order.index(min_loss)
            rows = [r for r in rows if order.index(r.potential_loss_level) >= cutoff]
        return rows

    # --- internals ---
    @staticmethod
    def _evaluate(proposed: dict[str, Any], human: dict[str, Any]) -> tuple[float, str]:
        """Return (diff_score 0..1, potential_loss_level). 1.0 == identical."""
        if not human:
            # human did nothing: potential loss scales with how risky the proposal was
            proposed_tools = {t.get("tool") for t in proposed.get("tool_calls", []) if isinstance(t, dict)}
            if proposed_tools & _HIGH_LOSS_PROPOSED_ACTIONS:
                return 0.0, PotentialLossLevel.HIGH.value
            if proposed.get("requires_human"):
                return 0.3, PotentialLossLevel.LOW.value
            return 0.5, PotentialLossLevel.MEDIUM.value

        same_intent = proposed.get("intent") == human.get("intent")
        p_tools = set(t.get("tool") for t in proposed.get("tool_calls", []) if isinstance(t, dict))
        h_tools = set(t.get("tool") for t in human.get("tool_calls", []) if isinstance(t, dict))
        if same_intent and p_tools == h_tools:
            return 1.0, PotentialLossLevel.NONE.value
        if p_tools == h_tools:
            return 0.7, PotentialLossLevel.LOW.value
        # tools differ; if AI proposed a high-loss write the human skipped -> high
        if p_tools & _HIGH_LOSS_PROPOSED_ACTIONS and not (h_tools & _HIGH_LOSS_PROPOSED_ACTIONS):
            return 0.2, PotentialLossLevel.HIGH.value
        return 0.4, PotentialLossLevel.MEDIUM.value

    async def _require(self, shadow_id: str) -> ShadowAction:
        action = await self.get(shadow_id)
        if action is None:
            raise NotFoundError("shadow action", shadow_id)
        return action
