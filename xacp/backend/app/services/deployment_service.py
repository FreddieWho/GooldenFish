"""Deployment Candidate service (spec §9.18, §11.28).

Every code/config/adapter/prompt upgrade forms a candidate that is gated:
CREATED → STATIC_CHECKED → TESTED → EVALUATED → AWAITING_APPROVAL → CANARY →
PROMOTED. Any stage may REJECT; PROMOTED may ROLL_BACK. The candidate binds its
source, diff, SBOM, evaluation result, security findings, migration impact,
rollback plan, canary scope and approval record. An agent may never copy a
workspace straight into the production directory.
"""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import DeploymentCandidateState
from app.core.result import ConflictError, NotFoundError
from app.core.state_machine import DEPLOYMENT_CANDIDATE_STATE_MACHINE
from app.models.deployment import DeploymentCandidate
from app.models.evaluation import EvaluationRun
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# refs that must be present before a candidate may pass static check
_REQUIRED_REFS = ("diff_ref", "sbom_ref", "rollback_plan_ref", "migration_plan_ref")


class DeploymentCandidateService(BaseService):
    """Gated lifecycle for upgrade candidates."""

    # --- create ---
    async def create(
        self,
        candidate_type: str,
        *,
        source_ref: Optional[str] = None,
        source_commit: Optional[str] = None,
        version: Optional[str] = None,
        diff_ref: Optional[str] = None,
        sbom_ref: Optional[str] = None,
        migration_plan_ref: Optional[str] = None,
        rollback_plan_ref: Optional[str] = None,
        security_findings: Optional[dict[str, Any]] = None,
        canary_scope: Optional[dict[str, Any]] = None,
    ) -> DeploymentCandidate:
        candidate = DeploymentCandidate(
            id=gen_ulid(),
            candidate_type=candidate_type,
            source_ref=source_ref,
            source_commit=source_commit,
            version=version,
            state=DeploymentCandidateState.CREATED.value,
            diff_ref=diff_ref,
            sbom_ref=sbom_ref,
            migration_plan_ref=migration_plan_ref,
            rollback_plan_ref=rollback_plan_ref,
            security_findings_jsonb=security_findings or {},
            canary_scope_jsonb=canary_scope or {},
            created_at=_utcnow(),
        )
        self.db.add(candidate)
        await self.db.flush()
        return candidate

    # --- static check ---
    async def validate(self, candidate_id: str, *, security_findings: Optional[dict[str, Any]] = None) -> DeploymentCandidate:
        """Static analysis gate: required refs + security scan (spec §9.18)."""
        cand = await self._require(candidate_id)
        if security_findings is not None:
            cand.security_findings_jsonb = security_findings

        missing = [r for r in _REQUIRED_REFS if not getattr(cand, r)]
        findings = cand.security_findings_jsonb or {}
        blocking = findings.get("blocking", [])

        if missing or blocking:
            cand.state = DeploymentCandidateState.REJECTED.value
            cand.security_findings_jsonb = {
                **findings,
                "static_check": {"missing_refs": missing, "blocking": blocking},
            }
            await self.db.flush()
            raise ConflictError(
                f"static check failed: missing_refs={missing} blocking={blocking}"
            )

        self._transition(cand, DeploymentCandidateState.STATIC_CHECKED.value)
        cand.security_findings_jsonb = {**findings, "static_check": {"passed": True}}
        await self.db.flush()
        return cand

    # --- test ---
    async def mark_tested(self, candidate_id: str) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        self._transition(cand, DeploymentCandidateState.TESTED.value)
        await self.db.flush()
        return cand

    # --- evaluation ---
    async def mark_evaluated(
        self, candidate_id: str, evaluation_run_id: str
    ) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        run = await self._get_run(evaluation_run_id)
        summary = run.summary_jsonb or {}
        if not summary.get("gate_passed"):
            cand.state = DeploymentCandidateState.REJECTED.value
            cand.evaluation_run_id = evaluation_run_id
            await self.db.flush()
            raise ConflictError("evaluation run did not pass its gate (hard failures present)")
        cand.evaluation_run_id = evaluation_run_id
        self._transition(cand, DeploymentCandidateState.EVALUATED.value)
        await self.db.flush()
        return cand

    # --- approval ---
    async def request_approval(
        self, candidate_id: str, approval_request_id: str
    ) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        cand.approval_request_id = approval_request_id
        self._transition(cand, DeploymentCandidateState.AWAITING_APPROVAL.value)
        await self.db.flush()
        return cand

    # --- canary / promote / rollback ---
    async def canary(self, candidate_id: str, canary_scope: dict[str, Any]) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        cand.canary_scope_jsonb = canary_scope
        self._transition(cand, DeploymentCandidateState.CANARY.value)
        await self.db.flush()
        return cand

    async def promote(self, candidate_id: str) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        self._transition(cand, DeploymentCandidateState.PROMOTED.value)
        cand.promoted_at = _utcnow()
        await self.db.flush()
        return cand

    async def rollback(self, candidate_id: str) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        self._transition(cand, DeploymentCandidateState.ROLLED_BACK.value)
        cand.rolled_back_at = _utcnow()
        await self.db.flush()
        return cand

    async def reject(self, candidate_id: str, *, reason: Optional[str] = None) -> DeploymentCandidate:
        cand = await self._require(candidate_id)
        self._transition(cand, DeploymentCandidateState.REJECTED.value)
        if reason:
            cand.security_findings_jsonb = {**(cand.security_findings_jsonb or {}), "reject_reason": reason}
        await self.db.flush()
        return cand

    # --- reads ---
    async def get(self, candidate_id: str) -> Optional[DeploymentCandidate]:
        res = await self.db.execute(
            select(DeploymentCandidate).where(DeploymentCandidate.id == candidate_id)
        )
        return res.scalar_one_or_none()

    async def list(self, *, state: Optional[str] = None, candidate_type: Optional[str] = None, limit: int = 100) -> list[DeploymentCandidate]:
        conds = []
        if state:
            conds.append(DeploymentCandidate.state == state)
        if candidate_type:
            conds.append(DeploymentCandidate.candidate_type == candidate_type)
        res = await self.db.execute(
            select(DeploymentCandidate).where(*conds).order_by(DeploymentCandidate.created_at.desc()).limit(limit)
        )
        return list(res.scalars().all())

    # --- internals ---
    @staticmethod
    def _transition(cand: DeploymentCandidate, new_state: str) -> None:
        DEPLOYMENT_CANDIDATE_STATE_MACHINE.validate(cand.state, new_state)
        cand.state = new_state

    async def _require(self, candidate_id: str) -> DeploymentCandidate:
        cand = await self.get(candidate_id)
        if cand is None:
            raise NotFoundError("deployment candidate", candidate_id)
        return cand

    async def _get_run(self, run_id: str) -> EvaluationRun:
        res = await self.db.execute(select(EvaluationRun).where(EvaluationRun.id == run_id))
        run = res.scalar_one_or_none()
        if run is None:
            raise NotFoundError("evaluation run", run_id)
        return run
