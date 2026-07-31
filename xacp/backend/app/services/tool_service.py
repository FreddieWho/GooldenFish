"""Tool Registry + Tool Gateway (spec §9.14, §11.20, §11.21, §12.11).

All callers (human, agent, MCP, skill, CLI, internal automation) go through the
same registry. The gateway re-evaluates the risk matrix at execution time and
never trusts the agent's planning-phase decision.
"""

import json
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import (
    ActorType,
    ApprovalStatus,
    AutonomyLevel,
    RiskDecision,
    ToolInvocationState,
)
from app.core.idempotency import make_deterministic_key
from app.core.result import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.risk_matrix import decide, is_draft_only, is_forbidden, needs_approval, required_approvals
from app.core.state_machine import TOOL_INVOCATION_STATE_MACHINE
from app.models.tool import ToolInvocation, ToolRegistry
from app.services.approval_service import ApprovalService
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


ToolHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolRegistryService(BaseService):
    """Register, look up and dry-run tools."""

    async def register(
        self,
        tool_id: str,
        provider: str,
        *,
        version: int = 1,
        description: Optional[str] = None,
        risk_class: str = "R0",
        side_effect: bool = False,
        idempotency_required: bool = False,
        allowed_autonomy_levels: Optional[list[str]] = None,
        approval_policy: Optional[dict[str, Any]] = None,
        input_schema: Optional[dict[str, Any]] = None,
        output_schema: Optional[dict[str, Any]] = None,
        timeout_seconds: int = 30,
        enabled: bool = True,
    ) -> ToolRegistry:
        existing = await self.get(tool_id, version)
        if existing is not None:
            raise ConflictError(f"tool {tool_id} v{version} already registered")
        tool = ToolRegistry(
            id=gen_ulid(),
            tool_id=tool_id,
            version=version,
            provider=provider,
            description=description,
            risk_class=risk_class,
            side_effect=side_effect,
            idempotency_required=idempotency_required,
            allowed_autonomy_levels_jsonb=allowed_autonomy_levels,
            approval_policy_jsonb=approval_policy,
            input_schema_jsonb=input_schema,
            output_schema_jsonb=output_schema,
            timeout_seconds=timeout_seconds,
            enabled=enabled,
        )
        self.db.add(tool)
        await self.db.flush()
        await self.audit(
            "tool.registered",
            resource_type="tool_registry",
            resource_id=tool.id,
            input_data={"tool_id": tool_id, "version": version, "risk_class": risk_class},
        )
        return tool

    async def get(self, tool_id: str, version: Optional[int] = None) -> Optional[ToolRegistry]:
        stmt = select(ToolRegistry).where(ToolRegistry.tool_id == tool_id)
        if version is not None:
            stmt = stmt.where(ToolRegistry.version == version)
        stmt = stmt.order_by(ToolRegistry.version.desc()).limit(1)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def get_by_pk(self, pk: str) -> Optional[ToolRegistry]:
        res = await self.db.execute(select(ToolRegistry).where(ToolRegistry.id == pk))
        return res.scalar_one_or_none()

    async def list(
        self, *, risk_class: Optional[str] = None, enabled: Optional[bool] = None
    ) -> list[ToolRegistry]:
        conds = []
        if risk_class:
            conds.append(ToolRegistry.risk_class == risk_class)
        if enabled is not None:
            conds.append(ToolRegistry.enabled == enabled)
        res = await self.db.execute(
            select(ToolRegistry).where(*conds).order_by(ToolRegistry.tool_id, ToolRegistry.version)
        )
        return list(res.scalars().all())

    async def set_enabled(self, tool_id: str, version: int, enabled: bool) -> ToolRegistry:
        tool = await self._require(tool_id, version)
        tool.enabled = enabled
        await self.db.flush()
        return tool

    async def dry_run(
        self, tool_id: str, payload: dict[str, Any], *, autonomy_level: str = "L1"
    ) -> dict[str, Any]:
        """Validate input and report what would happen, without side effects."""
        tool = await self._require(tool_id)
        errors = validate_against_schema(payload, tool.input_schema_jsonb)
        decision = decide(tool.risk_class, autonomy_level)
        return {
            "tool_id": tool.tool_id,
            "version": tool.version,
            "risk_class": tool.risk_class,
            "side_effect": tool.side_effect,
            "autonomy_level": autonomy_level,
            "decision": decision,
            "required_approvals": required_approvals(decision),
            "would_execute": decision in {RiskDecision.AUTO.value, RiskDecision.CONDITIONAL_AUTO.value,
                                          RiskDecision.STRICT_ALLOWLIST.value, RiskDecision.LIMITED_AUTO.value},
            "input_valid": not errors,
            "input_errors": errors,
        }

    async def _require(self, tool_id: str, version: Optional[int] = None) -> ToolRegistry:
        tool = await self.get(tool_id, version)
        if tool is None:
            raise NotFoundError("tool", f"{tool_id}" + (f" v{version}" if version else ""))
        return tool


class ToolGateway(BaseService):
    """Enforce the risk matrix at execution time (spec §9.14).

    Unregistered tools can never be called; disabled tools can never be called;
    the decision is recomputed here regardless of what the caller claims.
    """

    def __init__(self, db, handlers: Optional[dict[str, ToolHandler]] = None):
        super().__init__(db)
        self.handlers: dict[str, ToolHandler] = handlers or {}
        self.registry = ToolRegistryService(db)
        self.approvals = ApprovalService(db)

    def register_handler(self, tool_id: str, handler: ToolHandler) -> None:
        self.handlers[tool_id] = handler

    async def invoke(
        self,
        tool_id: str,
        payload: dict[str, Any],
        *,
        autonomy_level: str = AutonomyLevel.L1.value,
        actor_type: str = ActorType.AI.value,
        actor_id: Optional[str] = None,
        account_id: Optional[str] = None,
        agent_run_id: Optional[str] = None,
        version: Optional[int] = None,
        idempotency_key: Optional[str] = None,
        approval_request_id: Optional[str] = None,
        allowlist_ok: bool = False,
        gate_passed: bool = False,
    ) -> ToolInvocation:
        """Run a tool through the full gate. Returns the invocation record."""
        tool = await self.registry.get(tool_id, version)
        if tool is None:
            # spec Gate 0: unregistered tools must not be callable
            raise ForbiddenError(f"tool not registered: {tool_id}")
        if not tool.enabled:
            raise ForbiddenError(f"tool disabled: {tool_id}")

        # per-tool autonomy allowlist overrides the matrix downward
        allowed_levels = tool.allowed_autonomy_levels_jsonb
        if allowed_levels and autonomy_level not in allowed_levels:
            raise ForbiddenError(
                f"tool {tool_id} not permitted at autonomy {autonomy_level}",
                details={"allowed": allowed_levels},
            )

        decision = decide(tool.risk_class, autonomy_level)

        # idempotency for side-effecting tools
        if tool.idempotency_required and not idempotency_key:
            idempotency_key = make_deterministic_key(
                "tool",
                tool.tool_id,
                str(tool.version),
                account_id or "-",
                json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str),
            )
        if idempotency_key:
            prior = await self._find_by_key(tool.id, idempotency_key)
            if prior is not None:
                return prior

        inv = ToolInvocation(
            id=gen_ulid(),
            tool_registry_id=tool.id,
            agent_run_id=agent_run_id,
            actor_type=actor_type,
            actor_id=actor_id,
            account_id=account_id,
            approval_request_id=approval_request_id,
            idempotency_key=idempotency_key,
            input_jsonb=payload,
            state=ToolInvocationState.REQUESTED.value,
            risk_decision_jsonb={
                "risk_class": tool.risk_class,
                "autonomy_level": autonomy_level,
                "decision": decision,
                "evaluated_at": _utcnow().isoformat(),
            },
        )
        self.db.add(inv)
        await self.db.flush()

        # --- gate ---
        if is_forbidden(decision):
            return await self._deny(inv, f"{tool.risk_class} forbidden at {autonomy_level}")
        if is_draft_only(decision):
            return await self._deny(inv, f"{autonomy_level} may only produce drafts")

        if needs_approval(decision):
            if not approval_request_id:
                req = await self.approvals.create(
                    "tool_invocation",
                    tool.risk_class,
                    resource_type="tool",
                    resource_id=tool.tool_id,
                    requested_by=actor_id,
                    requested_action={"tool_id": tool.tool_id, "input": payload},
                    required_approvals=required_approvals(decision),
                )
                inv.approval_request_id = req.id
                self._transition(inv, ToolInvocationState.AWAITING_APPROVAL.value)
                await self.db.flush()
                return inv
            if not await self.approvals.is_granted(approval_request_id):
                self._transition(inv, ToolInvocationState.AWAITING_APPROVAL.value)
                await self.db.flush()
                return inv

        if decision == RiskDecision.STRICT_ALLOWLIST.value and not allowlist_ok:
            return await self._deny(inv, "resource not on strict allowlist for L4 R3")
        if decision == RiskDecision.LIMITED_AUTO.value and not gate_passed:
            return await self._deny(inv, "long-term gate not passed for L5 R3")

        self._transition(inv, ToolInvocationState.APPROVED.value)
        return await self.execute(inv, tool)

    async def execute(self, inv: ToolInvocation, tool: ToolRegistry) -> ToolInvocation:
        """Execute an approved invocation via its registered handler."""
        handler = self.handlers.get(tool.tool_id)
        self._transition(inv, ToolInvocationState.EXECUTING.value)
        inv.started_at = _utcnow()
        await self.db.flush()
        if handler is None:
            inv.output_jsonb = {"error": "no handler bound", "tool_id": tool.tool_id}
            self._transition(inv, ToolInvocationState.FAILED.value)
            inv.completed_at = _utcnow()
            await self.db.flush()
            return inv
        try:
            output = await handler(inv.input_jsonb or {})
            inv.output_jsonb = output
            self._transition(inv, ToolInvocationState.SUCCEEDED.value)
        except Exception as exc:  # noqa: BLE001 - recorded, not swallowed silently
            inv.output_jsonb = {"error": str(exc), "error_type": getattr(exc, "error_type", None)}
            self._transition(inv, ToolInvocationState.FAILED.value)
        inv.completed_at = _utcnow()
        await self.db.flush()
        await self.audit(
            "tool.invoked",
            actor_type=inv.actor_type,
            actor_id=inv.actor_id,
            resource_type="tool_invocation",
            resource_id=inv.id,
            input_data={"tool_id": tool.tool_id},
            output_data={"state": inv.state},
            result="SUCCESS" if inv.state == ToolInvocationState.SUCCEEDED.value else "FAILURE",
        )
        return inv

    async def resume_after_approval(self, invocation_id: str) -> ToolInvocation:
        """Continue an AWAITING_APPROVAL invocation once approval is granted."""
        inv = await self.get_invocation(invocation_id)
        if inv is None:
            raise NotFoundError("tool invocation", invocation_id)
        if inv.state != ToolInvocationState.AWAITING_APPROVAL.value:
            raise ConflictError(f"invocation is {inv.state}, not AWAITING_APPROVAL")
        if not inv.approval_request_id or not await self.approvals.is_granted(
            inv.approval_request_id
        ):
            raise ForbiddenError("approval not granted or expired")
        tool = await self.registry.get_by_pk(inv.tool_registry_id)
        if tool is None or not tool.enabled:
            raise ForbiddenError("tool no longer available")
        # re-evaluate the matrix at execution time, never trust the earlier decision
        rd = inv.risk_decision_jsonb or {}
        decision = decide(tool.risk_class, rd.get("autonomy_level", AutonomyLevel.L1.value))
        if is_forbidden(decision) or is_draft_only(decision):
            return await self._deny(inv, "risk decision changed since approval")
        self._transition(inv, ToolInvocationState.APPROVED.value)
        return await self.execute(inv, tool)

    async def get_invocation(self, invocation_id: str) -> Optional[ToolInvocation]:
        res = await self.db.execute(
            select(ToolInvocation).where(ToolInvocation.id == invocation_id)
        )
        return res.scalar_one_or_none()

    async def list_invocations(
        self, *, agent_run_id: Optional[str] = None, state: Optional[str] = None, limit: int = 200
    ) -> list[ToolInvocation]:
        conds = []
        if agent_run_id:
            conds.append(ToolInvocation.agent_run_id == agent_run_id)
        if state:
            conds.append(ToolInvocation.state == state)
        res = await self.db.execute(select(ToolInvocation).where(*conds).limit(limit))
        return list(res.scalars().all())

    # --- internal ---
    async def _find_by_key(self, tool_pk: str, key: str) -> Optional[ToolInvocation]:
        res = await self.db.execute(
            select(ToolInvocation).where(
                ToolInvocation.tool_registry_id == tool_pk,
                ToolInvocation.idempotency_key == key,
            )
        )
        return res.scalars().first()

    async def _deny(self, inv: ToolInvocation, reason: str) -> ToolInvocation:
        self._transition(inv, ToolInvocationState.DENIED.value)
        inv.output_jsonb = {"denied_reason": reason}
        inv.completed_at = _utcnow()
        await self.db.flush()
        await self.audit(
            "tool.denied",
            actor_type=inv.actor_type,
            actor_id=inv.actor_id,
            resource_type="tool_invocation",
            resource_id=inv.id,
            output_data={"reason": reason},
            result="DENIED",
        )
        return inv

    @staticmethod
    def _transition(inv: ToolInvocation, new_state: str) -> None:
        TOOL_INVOCATION_STATE_MACHINE.validate(inv.state, new_state)
        inv.state = new_state


def validate_against_schema(
    payload: dict[str, Any], schema: Optional[dict[str, Any]]
) -> list[str]:
    """Minimal JSON-schema-ish validation (required keys + primitive types)."""
    if not schema:
        return []
    errors: list[str] = []
    required = schema.get("required", [])
    props: dict[str, Any] = schema.get("properties", {})
    for key in required:
        if key not in payload:
            errors.append(f"missing required field: {key}")
    type_map = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "object": dict,
        "array": list,
    }
    for key, spec in props.items():
        if key not in payload:
            continue
        expected = type_map.get(spec.get("type", ""))
        if expected and not isinstance(payload[key], expected):
            errors.append(f"field {key} must be {spec.get('type')}")
    return errors
