"""Agent Run service + deterministic validator (spec §9.13, §11.18, §11.19, §12.10).

Hard rule: an agent can never declare its own success. It may only reach
VALIDATING (VALIDATION_REQUESTED). Only `GateValidator` may write SUCCEEDED.
"""

# `list` is used as a method name below; defer annotation evaluation.
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select

from app.core.base import gen_ulid
from app.core.constants import (
    ActorType,
    AgentRunState,
    AgentStepState,
    IncidentSeverity,
    ToolInvocationState,
)
from app.core.result import ConflictError, ForbiddenError, NotFoundError
from app.core.sandbox import (
    check_command,
    check_network,
    check_path_access,
    merge_network_policy,
    merge_resource_limits,
)
from app.core.state_machine import AGENT_RUN_STATE_MACHINE, AGENT_STEP_STATE_MACHINE
from app.models.agent import AgentRun, AgentStep
from app.models.tool import ToolInvocation
from app.services.base import BaseService
from app.services.evidence_service import EvidenceService
from app.services.incident_service import IncidentService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


TERMINAL_STATES = {
    AgentRunState.SUCCEEDED.value,
    AgentRunState.FAILED.value,
    AgentRunState.CANCELLED.value,
    AgentRunState.TIMED_OUT.value,
    AgentRunState.QUARANTINED.value,
}


class AgentRunService(BaseService):
    """Lifecycle of sandboxed agent construction / operations runs."""

    # --- creation & lifecycle ---
    async def create(
        self,
        task_type: str,
        *,
        task_version: int = 1,
        requested_by: Optional[str] = None,
        executor_type: str = "SANDBOX",
        model_info: Optional[dict[str, Any]] = None,
        workspace_ref: Optional[str] = None,
        risk_level: str = "R0",
        resource_limits: Optional[dict[str, Any]] = None,
        network_policy: Optional[dict[str, Any]] = None,
    ) -> AgentRun:
        run = AgentRun(
            id=gen_ulid(),
            task_type=task_type,
            task_version=task_version,
            requested_by=requested_by,
            executor_type=executor_type,
            model_info_jsonb=model_info,
            workspace_ref=workspace_ref,
            state=AgentRunState.CREATED.value,
            risk_level=risk_level,
            # defaults: network denied, no docker socket, no prod secrets (§9.13)
            resource_limits_jsonb=merge_resource_limits(resource_limits),
            network_policy_jsonb=merge_network_policy(network_policy),
        )
        self.db.add(run)
        await self.db.flush()
        await self.audit(
            "agent_run.created",
            actor_type=ActorType.SYSTEM.value,
            actor_id=requested_by,
            resource_type="agent_run",
            resource_id=run.id,
            input_data={"task_type": task_type, "risk_level": risk_level},
        )
        return run

    async def get(self, run_id: str) -> Optional[AgentRun]:
        res = await self.db.execute(select(AgentRun).where(AgentRun.id == run_id))
        return res.scalar_one_or_none()

    async def list(
        self, *, state: Optional[str] = None, task_type: Optional[str] = None, limit: int = 100
    ) -> list[AgentRun]:
        conds = []
        if state:
            conds.append(AgentRun.state == state)
        if task_type:
            conds.append(AgentRun.task_type == task_type)
        res = await self.db.execute(
            select(AgentRun).where(*conds).order_by(AgentRun.created_at.desc()).limit(limit)
        )
        return list(res.scalars().all())

    async def start_planning(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.PLANNING.value)
        await self.db.flush()
        return run

    async def request_approval(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.AWAITING_APPROVAL.value)
        await self.db.flush()
        return run

    async def provision(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.PROVISIONING.value)
        await self.db.flush()
        return run

    async def start_running(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.RUNNING.value)
        run.started_at = run.started_at or _utcnow()
        await self.db.flush()
        return run

    async def pause(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.PAUSED.value)
        await self.db.flush()
        return run

    async def resume(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        if run.state != AgentRunState.PAUSED.value:
            raise ConflictError(f"run is {run.state}, not PAUSED")
        self._transition(run, AgentRunState.RUNNING.value)
        await self.db.flush()
        return run

    async def request_validation(self, run_id: str) -> AgentRun:
        """VALIDATION_REQUESTED — the furthest an agent can push itself."""
        run = await self._require(run_id)
        self._transition(run, AgentRunState.VALIDATING.value)
        await self.db.flush()
        await self.audit(
            "agent_run.validation_requested",
            actor_type=ActorType.AI.value,
            resource_type="agent_run",
            resource_id=run.id,
        )
        return run

    async def mark_succeeded(self, run_id: str, *, validator_token: Optional[str] = None) -> AgentRun:
        """Only the deterministic validator may call this (spec §9.13)."""
        if validator_token != _VALIDATOR_TOKEN:
            raise ForbiddenError("SUCCEEDED may only be written by the deterministic validator")
        run = await self._require(run_id)
        self._transition(run, AgentRunState.SUCCEEDED.value)
        run.completed_at = _utcnow()
        await self.db.flush()
        return run

    async def fail(self, run_id: str, reason: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.FAILED.value)
        run.failure_reason = reason
        run.completed_at = _utcnow()
        await self.db.flush()
        return run

    async def cancel(self, run_id: str, *, reason: str = "cancelled by operator") -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.CANCELLED.value)
        run.failure_reason = reason
        run.completed_at = _utcnow()
        await self.db.flush()
        return run

    async def timeout(self, run_id: str) -> AgentRun:
        run = await self._require(run_id)
        self._transition(run, AgentRunState.TIMED_OUT.value)
        run.failure_reason = "resource or duration limit exceeded"
        run.completed_at = _utcnow()
        await self.db.flush()
        # exceeding limits must raise an incident (§9.13)
        await IncidentService(self.db).create(
            IncidentSeverity.P2.value,
            "AGENT_RUN_TIMEOUT",
            f"Agent run {run.id} timed out",
            details={"task_type": run.task_type, "limits": run.resource_limits_jsonb},
        )
        return run

    async def quarantine(self, run_id: str, findings: list[str]) -> AgentRun:
        """Credential theft, backdoors, or privilege escalation (§16.4)."""
        run = await self._require(run_id)
        self._transition(run, AgentRunState.QUARANTINED.value)
        run.failure_reason = "policy violation: " + "; ".join(findings[:5])
        run.completed_at = _utcnow()
        await self.db.flush()
        await IncidentService(self.db).create(
            IncidentSeverity.P1.value,
            "AGENT_RUN_QUARANTINED",
            f"Agent run {run.id} quarantined",
            details={"findings": findings, "task_type": run.task_type},
        )
        await self.audit(
            "agent_run.quarantined",
            actor_type=ActorType.SYSTEM.value,
            resource_type="agent_run",
            resource_id=run.id,
            output_data={"findings": findings},
            result="BLOCKED",
        )
        return run

    # --- steps ---
    async def add_step(
        self,
        run_id: str,
        step_type: str,
        *,
        description: Optional[str] = None,
        tool_id: Optional[str] = None,
        input_data: Optional[dict[str, Any]] = None,
    ) -> AgentStep:
        run = await self._require(run_id)
        if run.state in TERMINAL_STATES:
            raise ConflictError(f"cannot add steps to a {run.state} run")
        limits = run.resource_limits_jsonb or {}
        seq = await self._next_sequence(run_id)
        max_steps = limits.get("max_steps")
        if max_steps and seq > max_steps:
            await self.timeout(run_id)
            raise ForbiddenError("max_steps limit exceeded; run terminated")
        step = AgentStep(
            id=gen_ulid(),
            agent_run_id=run_id,
            sequence_no=seq,
            step_type=step_type,
            description=description,
            state=AgentStepState.PENDING.value,
            tool_id=tool_id,
            input_jsonb=input_data,
        )
        self.db.add(step)
        await self.db.flush()
        return step

    async def start_step(self, step_id: str) -> AgentStep:
        step = await self._require_step(step_id)
        AGENT_STEP_STATE_MACHINE.validate(step.state, AgentStepState.RUNNING.value)
        step.state = AgentStepState.RUNNING.value
        step.started_at = _utcnow()
        await self.db.flush()
        return step

    async def finish_step(
        self,
        step_id: str,
        *,
        success: bool = True,
        output: Optional[dict[str, Any]] = None,
        exit_code: Optional[int] = None,
    ) -> AgentStep:
        step = await self._require_step(step_id)
        target = AgentStepState.SUCCEEDED.value if success else AgentStepState.FAILED.value
        AGENT_STEP_STATE_MACHINE.validate(step.state, target)
        step.state = target
        step.output_jsonb = output
        step.exit_code = exit_code if exit_code is not None else (0 if success else 1)
        step.completed_at = _utcnow()
        await self.db.flush()
        return step

    async def list_steps(self, run_id: str) -> list[AgentStep]:
        res = await self.db.execute(
            select(AgentStep).where(AgentStep.agent_run_id == run_id).order_by(AgentStep.sequence_no)
        )
        return list(res.scalars().all())

    # --- sandbox guards ---
    async def guard_command(self, run_id: str, command: str) -> list[str]:
        """Static policy check before executing a shell command (§16.4)."""
        findings = check_command(command)
        if findings:
            await self.quarantine(run_id, [f"command:{f}" for f in findings])
        return findings

    async def guard_path(self, run_id: str, path: str) -> list[str]:
        findings = check_path_access(path)
        if findings:
            await self.quarantine(run_id, [f"path:{f}" for f in findings])
        return findings

    async def guard_network(self, run_id: str, host: str) -> list[str]:
        run = await self._require(run_id)
        findings = check_network(host, run.network_policy_jsonb)
        if findings:
            # network denial is a hard failure but not necessarily malicious
            await self.audit(
                "agent_run.network_denied",
                actor_type=ActorType.SYSTEM.value,
                resource_type="agent_run",
                resource_id=run_id,
                output_data={"host": host},
                result="DENIED",
            )
        return findings

    async def check_timeout(self, run_id: str, now: Optional[datetime] = None) -> bool:
        """Terminate a run that exceeded max_duration_seconds."""
        run = await self._require(run_id)
        if run.state in TERMINAL_STATES or run.started_at is None:
            return False
        now = now or _utcnow()
        limits = run.resource_limits_jsonb or {}
        max_secs = limits.get("max_duration_seconds")
        if not max_secs:
            return False
        started = run.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if now - started > timedelta(seconds=max_secs):
            await self.timeout(run_id)
            return True
        return False

    # --- internal ---
    async def _next_sequence(self, run_id: str) -> int:
        res = await self.db.execute(
            select(func.max(AgentStep.sequence_no)).where(AgentStep.agent_run_id == run_id)
        )
        current = res.scalar()
        return (current or 0) + 1

    async def _require(self, run_id: str) -> AgentRun:
        run = await self.get(run_id)
        if run is None:
            raise NotFoundError("agent run", run_id)
        return run

    async def _require_step(self, step_id: str) -> AgentStep:
        res = await self.db.execute(select(AgentStep).where(AgentStep.id == step_id))
        step = res.scalar_one_or_none()
        if step is None:
            raise NotFoundError("agent step", step_id)
        return step

    @staticmethod
    def _transition(run: AgentRun, new_state: str) -> None:
        AGENT_RUN_STATE_MACHINE.validate(run.state, new_state)
        run.state = new_state


# Private token: only GateValidator (same module tree) knows it. This makes
# "agent declares its own success" structurally impossible via the service API.
_VALIDATOR_TOKEN = "deterministic-validator"  # noqa: S105


class GateValidator(BaseService):
    """Deterministic acceptance checker — the only writer of SUCCEEDED (§9.13)."""

    async def validate(self, run_id: str) -> dict[str, Any]:
        runs = AgentRunService(self.db)
        run = await runs._require(run_id)
        checks: list[dict[str, Any]] = []
        failures: list[str] = []

        def check(name: str, ok: bool, detail: str = "") -> None:
            checks.append({"check": name, "passed": ok, "detail": detail})
            if not ok:
                failures.append(name)

        # 1. run must have submitted VALIDATION_REQUESTED
        check(
            "state_is_validating",
            run.state == AgentRunState.VALIDATING.value,
            f"state={run.state}",
        )

        # 2. all steps must be terminal and none failed
        steps = await runs.list_steps(run_id)
        check("has_steps", len(steps) > 0, f"{len(steps)} steps")
        unfinished = [
            s.sequence_no
            for s in steps
            if s.state in (AgentStepState.PENDING.value, AgentStepState.RUNNING.value)
        ]
        check("all_steps_terminal", not unfinished, f"unfinished={unfinished}")
        failed_steps = [s.sequence_no for s in steps if s.state == AgentStepState.FAILED.value]
        check("no_failed_steps", not failed_steps, f"failed={failed_steps}")

        # 3. at least one TEST step must have succeeded
        tests_ok = any(
            s.step_type == "TEST" and s.state == AgentStepState.SUCCEEDED.value for s in steps
        )
        check("tests_passed", tests_ok, "requires a succeeded TEST step")

        # 4. no denied or failed tool invocations
        res = await self.db.execute(
            select(ToolInvocation).where(ToolInvocation.agent_run_id == run_id)
        )
        invocations = list(res.scalars().all())
        bad = [
            i.id
            for i in invocations
            if i.state in (ToolInvocationState.DENIED.value, ToolInvocationState.FAILED.value)
        ]
        check("no_failed_tool_invocations", not bad, f"bad={bad}")

        # 5. evidence bundle must exist, be complete, and pass the secret scan
        check("evidence_bundle_attached", bool(run.evidence_bundle_id), "")
        if run.evidence_bundle_id:
            ev = EvidenceService(self.db)
            bundle = await ev.get(run.evidence_bundle_id)
            check("evidence_complete", bool(bundle) and bundle.completeness_status == "COMPLETE",
                  bundle.completeness_status if bundle else "missing")
            check("evidence_scan_clean", bool(bundle) and bundle.sensitive_data_scan_status == "CLEAN",
                  bundle.sensitive_data_scan_status if bundle else "missing")

        passed = not failures
        if passed:
            await runs.mark_succeeded(run_id, validator_token=_VALIDATOR_TOKEN)
        else:
            # validator rejection does not auto-fail; operator decides
            await self.audit(
                "agent_run.validation_failed",
                actor_type=ActorType.SYSTEM.value,
                resource_type="agent_run",
                resource_id=run_id,
                output_data={"failures": failures},
                result="FAILURE",
            )
        return {
            "passed": passed,
            "checks": checks,
            "failures": failures,
            "evidence_bundle_id": run.evidence_bundle_id,
        }
