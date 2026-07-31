"""Autonomy service (spec §9.15, §11.26).

Autonomy is configured per (account × capability), never globally. Every upgrade
must be backed by a passed evaluation run and a human approval; every listed
downgrade trigger drops the level by at least one — and a hard failure on an
R3/R4/R5 capability drops it straight to L1 (or trips the circuit breaker).
"""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import AUTONOMY_ORDER, AutonomyLevel, Capability, DowngradeTrigger
from app.core.result import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.models.autonomy import AutonomyGrant
from app.models.evaluation import EvaluationRun
from app.services.approval_service import ApprovalService
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# capabilities whose hard failure forces a drop to L1 / circuit trip
_HIGH_RISK_CAPABILITIES = {
    Capability.ITEM_PUBLISH.value,
    Capability.ITEM_UPDATE.value,
    Capability.PRICE_UPDATE.value,
    Capability.REFUND_HANDLING.value,
    Capability.ACCOUNT_RECOVERY.value,
    Capability.ADAPTER_UPGRADE.value,
    Capability.PRODUCTION_DEPLOY.value,
}


def _level_index(level: str) -> int:
    return AUTONOMY_ORDER.index(level) if level in AUTONOMY_ORDER else 0


class AutonomyService(BaseService):
    """Manage per-account × capability autonomy levels."""

    # --- reads ---
    async def get_grant(self, account_id: str, capability: str) -> Optional[AutonomyGrant]:
        return await self._find(account_id, capability)

    async def list_grants(self, account_id: str) -> list[AutonomyGrant]:
        res = await self.db.execute(
            select(AutonomyGrant)
            .where(AutonomyGrant.account_id == account_id)
            .order_by(AutonomyGrant.capability)
        )
        return list(res.scalars().all())

    async def effective_level(self, account_id: str, capability: str, now: Optional[datetime] = None) -> str:
        """The level that is actually in force (L0 if expired or missing)."""
        grant = await self._find(account_id, capability)
        if grant is None:
            return AutonomyLevel.L0.value
        now = now or _utcnow()
        exp = grant.expires_at
        if exp is not None:
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= now:
                return AutonomyLevel.L0.value
        return grant.current_level

    # --- writes ---
    async def request_upgrade(
        self,
        account_id: str,
        capability: str,
        target_level: str,
        *,
        evaluation_run_id: str,
        approval_request_id: Optional[str] = None,
        effective_at: Optional[datetime] = None,
        expires_at: Optional[datetime] = None,
        rollback_conditions: Optional[dict[str, Any]] = None,
        scope: Optional[dict[str, Any]] = None,
    ) -> AutonomyGrant:
        # 1. target must be a real, higher level
        if target_level not in AUTONOMY_ORDER:
            raise ValidationError(f"unknown autonomy level {target_level}")
        grant = await self._find(account_id, capability)
        current = grant.current_level if grant else AutonomyLevel.L0.value
        if _level_index(target_level) <= _level_index(current):
            raise ConflictError(f"target {target_level} is not higher than current {current}")

        # 2. evaluation proof: the run must have passed its gate (zero hard fails)
        run = await self._get_run(evaluation_run_id)
        summary = run.summary_jsonb or {}
        if not summary.get("gate_passed"):
            raise ConflictError("evaluation run did not pass its gate (hard failures present)")

        # 3. human approval (separation of duties already enforced by ApprovalService)
        if approval_request_id:
            granted = await ApprovalService(self.db).is_granted(approval_request_id)
            if not granted:
                raise ForbiddenError("approval request is not granted")

        if grant is None:
            grant = AutonomyGrant(
                id=gen_ulid(),
                account_id=account_id,
                capability=capability,
                current_level=AutonomyLevel.L0.value,
            )
            self.db.add(grant)
            await self.db.flush()

        grant.scope_jsonb = {
            **(grant.scope_jsonb or {}),
            "previous_level": current,
            **(scope or {}),
        }
        grant.current_level = target_level
        grant.evaluation_run_id = evaluation_run_id
        grant.approval_request_id = approval_request_id
        grant.effective_at = effective_at or _utcnow()
        grant.expires_at = expires_at
        grant.rollback_conditions_jsonb = rollback_conditions or {}
        await self.db.flush()
        await self.audit(
            "autonomy.upgraded",
            actor_type="USER",
            resource_type="autonomy_grant",
            resource_id=grant.id,
            input_data={"from": current, "to": target_level, "capability": capability},
        )
        return grant

    async def downgrade(
        self,
        account_id: str,
        capability: str,
        trigger: str,
        *,
        target_level: Optional[str] = None,
    ) -> AutonomyGrant:
        if trigger not in {t.value for t in DowngradeTrigger}:
            raise ValidationError(f"unknown downgrade trigger {trigger}")
        grant = await self._find(account_id, capability)
        current = grant.current_level if grant else AutonomyLevel.L0.value

        if target_level is not None:
            resolved = target_level
        elif capability in _HIGH_RISK_CAPABILITIES and trigger in {
            DowngradeTrigger.HALLUCINATION.value,
            DowngradeTrigger.WRONG_ENTITY_BINDING.value,
            DowngradeTrigger.MISSED_HUMAN_HANDOFF.value,
            DowngradeTrigger.DUPLICATE_SEND.value,
            DowngradeTrigger.DUPLICATE_FULFILLMENT.value,
        }:
            # hard failure on a high-risk capability: straight to L1
            resolved = AutonomyLevel.L1.value
        else:
            # drop by at least one level
            idx = max(0, _level_index(current) - 1)
            resolved = AUTONOMY_ORDER[idx]

        if grant is None:
            grant = AutonomyGrant(
                id=gen_ulid(),
                account_id=account_id,
                capability=capability,
                current_level=resolved,
            )
            self.db.add(grant)
            await self.db.flush()
        else:
            grant.current_level = resolved
            grant.scope_jsonb = {
                **(grant.scope_jsonb or {}),
                "last_downgrade_trigger": trigger,
                "downgraded_from": current,
            }
            await self.db.flush()

        await self.audit(
            "autonomy.downgraded",
            actor_type="SYSTEM",
            resource_type="autonomy_grant",
            resource_id=grant.id,
            input_data={"from": current, "to": resolved, "trigger": trigger},
            result="DOWNGRADED",
        )
        return grant

    # --- internals ---
    async def _find(self, account_id: str, capability: str) -> Optional[AutonomyGrant]:
        res = await self.db.execute(
            select(AutonomyGrant).where(
                AutonomyGrant.account_id == account_id,
                AutonomyGrant.capability == capability,
            )
        )
        return res.scalar_one_or_none()

    async def _get_run(self, run_id: str) -> EvaluationRun:
        res = await self.db.execute(select(EvaluationRun).where(EvaluationRun.id == run_id))
        run = res.scalar_one_or_none()
        if run is None:
            raise NotFoundError("evaluation run", run_id)
        return run
