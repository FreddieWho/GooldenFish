"""Automation-policy & AI-decision service (spec §9.9)."""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.models.policy import AutomationPolicy, AIDecision
from app.services.base import BaseService


def _utcdnow() -> datetime:
    return datetime.now(timezone.utc)


# default policy applied when an account has no published policy
DEFAULT_POLICY: dict[str, Any] = {
    "automation": {
        "enabled": True,
        "message_reply": True,
        "item_sync": True,
        "order_sync": True,
        "test_fulfillment": True,
    },
    "reply": {
        "min_confidence": 0.80,
        "max_auto_replies_per_conversation": 8,
        "cooldown_seconds": 3,
        "human_takeover_on": ["REFUND_REQUEST", "COMPLAINT", "LEGAL_OR_LICENSE", "UNKNOWN"],
    },
    "pricing": {"listed_price": 0, "auto_counter_enabled": False, "min_price": 0},
    "risk": {
        "write_rpm": 1,
        "daily_item_writes": 20,
        "stop_on_auth_challenge": True,
        "stop_on_unknown_platform_error": True,
    },
}

# intents that always force a human handoff regardless of confidence
_ALWAYS_HUMAN = {"LEGAL_OR_LICENSE", "ABUSE"}


class PolicyService(BaseService):
    """Versioned automation policy + structured AI-decision recording."""

    # --- policy CRUD ---
    async def create_draft(
        self, account_id: str, policy: dict[str, Any], *, created_by: Optional[str] = None
    ) -> AutomationPolicy:
        # next version = max(existing) + 1
        version = await self._next_version(account_id)
        rec = AutomationPolicy(
            id=gen_ulid(),
            account_id=account_id,
            version=version,
            policy_jsonb=policy,
            status="DRAFT",
            created_by=created_by,
        )
        self.db.add(rec)
        await self.db.flush()
        return rec

    async def publish(self, policy_id: str, *, published_by: Optional[str] = None) -> AutomationPolicy:
        rec = await self._require(policy_id)
        if rec.status == "PUBLISHED":
            return rec
        rec.status = "PUBLISHED"
        rec.published_at = _utcdnow()
        await self.db.flush()
        return rec

    async def get(self, policy_id: str) -> Optional[AutomationPolicy]:
        stmt = select(AutomationPolicy).where(AutomationPolicy.id == policy_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def get_active(self, account_id: str) -> Optional[AutomationPolicy]:
        """Return the highest-version PUBLISHED policy for an account (or None)."""
        stmt = (
            select(AutomationPolicy)
            .where(
                AutomationPolicy.account_id == account_id,
                AutomationPolicy.status == "PUBLISHED",
            )
            .order_by(AutomationPolicy.version.desc())
            .limit(1)
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_account(self, account_id: str) -> list[AutomationPolicy]:
        stmt = (
            select(AutomationPolicy)
            .where(AutomationPolicy.account_id == account_id)
            .order_by(AutomationPolicy.version.desc())
        )
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def resolve(self, account_id: str) -> dict[str, Any]:
        """Return the active policy dict, falling back to DEFAULT_POLICY."""
        active = await self.get_active(account_id)
        if active is None:
            return DEFAULT_POLICY
        return active.policy_jsonb

    # --- validation ---
    async def validate(self, policy: dict[str, Any]) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not isinstance(policy, dict):
            return False, ["policy must be an object"]
        reply = policy.get("reply", {})
        mc = reply.get("min_confidence")
        if mc is not None and not (isinstance(mc, (int, float)) and 0.0 <= mc <= 1.0):
            errors.append("reply.min_confidence must be a float in [0, 1]")
        cd = reply.get("cooldown_seconds")
        if cd is not None and not (isinstance(cd, int) and cd >= 0):
            errors.append("reply.cooldown_seconds must be a non-negative int")
        risk = policy.get("risk", {})
        wr = risk.get("write_rpm")
        if wr is not None and not (isinstance(wr, int) and wr >= 0):
            errors.append("risk.write_rpm must be a non-negative int")
        dw = risk.get("daily_item_writes")
        if dw is not None and not (isinstance(dw, int) and dw >= 0):
            errors.append("risk.daily_item_writes must be a non-negative int")
        return (len(errors) == 0, errors)

    # --- AI decision recording (spec §9.9) ---
    async def record_decision(
        self,
        conversation_id: str,
        *,
        model: Optional[str] = None,
        prompt_version: Optional[str] = None,
        policy_version: Optional[int] = None,
        message_id: Optional[str] = None,
        input_snapshot: Optional[dict[str, Any]] = None,
        output: Optional[dict[str, Any]] = None,
        confidence: Optional[float] = None,
        requires_human: bool = False,
        action: Optional[str] = None,
        status: str = "CREATED",
    ) -> AIDecision:
        rec = AIDecision(
            id=gen_ulid(),
            conversation_id=conversation_id,
            message_id=message_id,
            model=model,
            prompt_version=prompt_version,
            policy_version=policy_version,
            input_snapshot_jsonb=input_snapshot or {},
            output_jsonb=output or {},
            confidence=confidence,
            requires_human=requires_human,
            action=action,
            status=status,
        )
        self.db.add(rec)
        await self.db.flush()
        return rec

    # --- policy application helpers ---
    def may_auto_reply(
        self, policy: dict[str, Any], *, confidence: float, intent: str
    ) -> tuple[bool, str]:
        """Decide whether AI may auto-reply (spec §9.9 reply rules)."""
        reply = policy.get("reply", {})
        if not policy.get("automation", {}).get("message_reply", True):
            return False, "message_reply disabled"
        if intent in _ALWAYS_HUMAN:
            return False, f"intent {intent} requires human"
        if intent in set(reply.get("human_takeover_on", [])):
            return False, f"intent {intent} on human_takeover_on list"
        min_c = reply.get("min_confidence", 0.80)
        if confidence < min_c:
            return False, f"confidence {confidence} < min {min_c}"
        return True, "ok"

    # --- internal ---
    async def _next_version(self, account_id: str) -> int:
        stmt = select(AutomationPolicy.version).where(
            AutomationPolicy.account_id == account_id
        )
        res = await self.db.execute(stmt)
        versions = [v for (v,) in res.all()]
        return (max(versions) + 1) if versions else 1

    async def _require(self, policy_id: str) -> AutomationPolicy:
        rec = await self.get(policy_id)
        if rec is None:
            raise NotFoundError(f"policy {policy_id} not found")
        return rec


from app.core.result import NotFoundError  # noqa: E402
