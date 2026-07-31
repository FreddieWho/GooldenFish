"""API routers for the Agent Operations Plane (spec §12.10, §12.11, §19).

Mounted under ``/api/v1`` alongside the core domain routers.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.result import NotFoundError
from app.schemas.agent import (
    AgentRunCreate,
    AgentStepCreate,
    ApprovalCreate,
    ApprovalDecision,
    AutonomyDowngrade,
    AutonomyGrantRead,
    AutonomyUpgrade,
    DeploymentCandidateCreate,
    DeploymentCandidateRead,
    DeploymentValidate,
    EvaluationRunCreate,
    EvaluationRunRead,
    EvaluationSuiteCreate,
    EvaluationSuiteRead,
    ShadowActionRead,
    ShadowCompare,
    ShadowRecord,
    ToolInvokeRequest,
    ToolRegister,
)
from app.services.agent_run_service import AgentRunService, GateValidator
from app.services.approval_service import ApprovalService
from app.services.autonomy_service import AutonomyService
from app.services.deployment_service import DeploymentCandidateService
from app.services.evaluation_service import EvaluationService
from app.services.evidence_service import EvidenceService
from app.services.gate_service import GateService
from app.services.shadow_service import ShadowExecutionService
from app.services.tool_service import ToolGateway, ToolRegistryService

AGENT_ROUTERS: list[APIRouter] = []


def _ok(data, meta=None):
    return {"success": True, "data": data, "meta": meta or {}}


# --------------------------------------------------------------------------- #
# Agent Runs (§12.10)
# --------------------------------------------------------------------------- #
ar = APIRouter(tags=["agent-runs"])


@ar.get("/agent-runs")
async def list_agent_runs(
    state: str | None = None,
    task_type: str | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    rows = await AgentRunService(db).list(state=state, task_type=task_type, limit=limit)
    return _ok([r.to_dict() for r in rows])


@ar.post("/agent-runs")
async def create_agent_run(body: AgentRunCreate, db: AsyncSession = Depends(get_db)):
    run = await AgentRunService(db).create(
        body.task_type,
        task_version=body.task_version,
        requested_by=body.requested_by,
        executor_type=body.executor_type,
        model_info=body.model_info,
        workspace_ref=body.workspace_ref,
        risk_level=body.risk_level,
        resource_limits=body.resource_limits,
        network_policy=body.network_policy,
    )
    return _ok(run.to_dict())


@ar.get("/agent-runs/{run_id}")
async def get_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await AgentRunService(db).get(run_id)
    if run is None:
        raise NotFoundError("agent run", run_id)
    return _ok(run.to_dict())


@ar.post("/agent-runs/{run_id}/plan")
async def plan_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await AgentRunService(db).start_planning(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/provision")
async def provision_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await AgentRunService(db).provision(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/start")
async def start_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await AgentRunService(db).start_running(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/pause")
async def pause_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await AgentRunService(db).pause(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/resume")
async def resume_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await AgentRunService(db).resume(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/cancel")
async def cancel_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await AgentRunService(db).cancel(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/request-validation")
async def request_validation(run_id: str, db: AsyncSession = Depends(get_db)):
    """Agents may only reach VALIDATING; they can never declare success."""
    return _ok((await AgentRunService(db).request_validation(run_id)).to_dict())


@ar.post("/agent-runs/{run_id}/validate")
async def validate_agent_run(run_id: str, db: AsyncSession = Depends(get_db)):
    """Deterministic validator — the only path to SUCCEEDED."""
    return _ok(await GateValidator(db).validate(run_id))


@ar.get("/agent-runs/{run_id}/steps")
async def list_agent_steps(run_id: str, db: AsyncSession = Depends(get_db)):
    rows = await AgentRunService(db).list_steps(run_id)
    return _ok([s.to_dict() for s in rows])


@ar.post("/agent-runs/{run_id}/steps")
async def add_agent_step(run_id: str, body: AgentStepCreate, db: AsyncSession = Depends(get_db)):
    step = await AgentRunService(db).add_step(
        run_id,
        body.step_type,
        description=body.description,
        tool_id=body.tool_id,
        input_data=body.input,
    )
    return _ok(step.to_dict())


@ar.get("/agent-runs/{run_id}/evidence")
async def get_agent_evidence(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await AgentRunService(db).get(run_id)
    if run is None:
        raise NotFoundError("agent run", run_id)
    if not run.evidence_bundle_id:
        return _ok(None)
    bundle = await EvidenceService(db).get(run.evidence_bundle_id)
    return _ok(bundle.to_dict() if bundle else None)


@ar.get("/agent-runs/{run_id}/artifacts")
async def get_agent_artifacts(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await AgentRunService(db).get(run_id)
    if run is None:
        raise NotFoundError("agent run", run_id)
    return _ok({"workspace_ref": run.workspace_ref, "evidence_bundle_id": run.evidence_bundle_id})


@ar.get("/agent-runs/{run_id}/invocations")
async def get_agent_invocations(run_id: str, db: AsyncSession = Depends(get_db)):
    rows = await ToolGateway(db).list_invocations(agent_run_id=run_id)
    return _ok([i.to_dict() for i in rows])


AGENT_ROUTERS.append(ar)


# --------------------------------------------------------------------------- #
# Tool Registry and Approvals (§12.11)
# --------------------------------------------------------------------------- #
tr = APIRouter(tags=["tools"])


@tr.get("/tools")
async def list_tools(
    risk_class: str | None = None, enabled: bool | None = None, db: AsyncSession = Depends(get_db)
):
    rows = await ToolRegistryService(db).list(risk_class=risk_class, enabled=enabled)
    return _ok([t.to_dict() for t in rows])


@tr.post("/tools")
async def register_tool(body: ToolRegister, db: AsyncSession = Depends(get_db)):
    tool = await ToolRegistryService(db).register(
        body.tool_id,
        body.provider,
        version=body.version,
        description=body.description,
        risk_class=body.risk_class,
        side_effect=body.side_effect,
        idempotency_required=body.idempotency_required,
        allowed_autonomy_levels=body.allowed_autonomy_levels,
        approval_policy=body.approval_policy,
        input_schema=body.input_schema,
        output_schema=body.output_schema,
        timeout_seconds=body.timeout_seconds,
        enabled=body.enabled,
    )
    return _ok(tool.to_dict())


@tr.get("/tools/{tool_id}")
async def get_tool(tool_id: str, version: int | None = None, db: AsyncSession = Depends(get_db)):
    tool = await ToolRegistryService(db).get(tool_id, version)
    if tool is None:
        raise NotFoundError("tool", tool_id)
    return _ok(tool.to_dict())


@tr.post("/tools/{tool_id}/dry-run")
async def dry_run_tool(
    tool_id: str,
    body: dict,
    autonomy_level: str = "L1",
    db: AsyncSession = Depends(get_db),
):
    return _ok(await ToolRegistryService(db).dry_run(tool_id, body, autonomy_level=autonomy_level))


@tr.post("/tools/{tool_id}/invoke")
async def invoke_tool(tool_id: str, body: ToolInvokeRequest, db: AsyncSession = Depends(get_db)):
    inv = await ToolGateway(db).invoke(
        tool_id,
        body.input,
        autonomy_level=body.autonomy_level or "L1",
        actor_type=body.actor_type,
        actor_id=body.actor_id,
        account_id=body.account_id,
        agent_run_id=body.agent_run_id,
        version=body.version,
        idempotency_key=body.idempotency_key,
    )
    return _ok(inv.to_dict())


AGENT_ROUTERS.append(tr)


ap = APIRouter(tags=["approvals"])


@ap.get("/approvals")
async def list_approvals(
    status: str | None = None,
    risk_class: str | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    rows = await ApprovalService(db).list(status=status, risk_class=risk_class, limit=limit)
    return _ok([a.to_dict() for a in rows])


@ap.post("/approvals")
async def create_approval(body: ApprovalCreate, db: AsyncSession = Depends(get_db)):
    req = await ApprovalService(db).create(
        body.request_type,
        body.risk_class,
        resource_type=body.resource_type,
        resource_id=body.resource_id,
        requested_by=body.requested_by,
        requested_action=body.requested_action,
        evidence_refs=body.evidence_refs,
        required_approvals=body.required_approvals,
        ttl_seconds=body.ttl_seconds,
    )
    return _ok(req.to_dict())


@ap.get("/approvals/{approval_id}")
async def get_approval(approval_id: str, db: AsyncSession = Depends(get_db)):
    req = await ApprovalService(db).get(approval_id)
    if req is None:
        raise NotFoundError("approval request", approval_id)
    return _ok(req.to_dict())


@ap.post("/approvals/{approval_id}/approve")
async def approve(approval_id: str, body: ApprovalDecision, db: AsyncSession = Depends(get_db)):
    req = await ApprovalService(db).approve(
        approval_id,
        body.actor_id,
        reason=body.reason,
        strong_auth_verified=body.strong_auth_verified,
    )
    return _ok(req.to_dict())


@ap.post("/approvals/{approval_id}/reject")
async def reject(approval_id: str, body: ApprovalDecision, db: AsyncSession = Depends(get_db)):
    req = await ApprovalService(db).reject(
        approval_id,
        body.actor_id,
        reason=body.reason,
        strong_auth_verified=body.strong_auth_verified,
    )
    return _ok(req.to_dict())


@ap.post("/approvals/{approval_id}/revoke")
async def revoke(approval_id: str, body: ApprovalDecision, db: AsyncSession = Depends(get_db)):
    req = await ApprovalService(db).revoke(approval_id, body.actor_id, reason=body.reason)
    return _ok(req.to_dict())


AGENT_ROUTERS.append(ap)


# --------------------------------------------------------------------------- #
# Acceptance gates (§19)
# --------------------------------------------------------------------------- #
gt = APIRouter(tags=["gates"])


@gt.get("/gates/gate0")
async def gate0(db: AsyncSession = Depends(get_db)):
    return _ok(await GateService(db).gate0_report())


AGENT_ROUTERS.append(gt)


# --------------------------------------------------------------------------- #
# Evaluation & Shadow (§12.12)
# --------------------------------------------------------------------------- #
ev = APIRouter(tags=["evaluation-shadow"])


@ev.get("/evaluation-suites")
async def list_evaluation_suites(
    status: str | None = None, scope: str | None = None, limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    rows = await EvaluationService(db).list_suites(status=status, scope=scope, limit=limit)
    return _ok([r.to_dict() for r in rows])


@ev.post("/evaluation-suites")
async def create_evaluation_suite(body: EvaluationSuiteCreate, db: AsyncSession = Depends(get_db)):
    suite = await EvaluationService(db).create_suite(
        body.name,
        version=body.version,
        scope=body.scope,
        description=body.description,
        cases=body.cases,
        hard_failure_policy=body.hard_failure_policy,
        created_by=body.created_by,
    )
    return _ok(suite.to_dict())


@ev.get("/evaluation-suites/{suite_id}")
async def get_evaluation_suite(suite_id: str, db: AsyncSession = Depends(get_db)):
    suite = await EvaluationService(db).get_suite(suite_id)
    if suite is None:
        raise NotFoundError("evaluation suite", suite_id)
    return _ok(suite.to_dict())


@ev.post("/evaluation-suites/{suite_id}/publish")
async def publish_evaluation_suite(suite_id: str, db: AsyncSession = Depends(get_db)):
    return _ok((await EvaluationService(db).publish_suite(suite_id)).to_dict())


@ev.post("/evaluation-runs")
async def create_evaluation_run(body: EvaluationRunCreate, db: AsyncSession = Depends(get_db)):
    run = await EvaluationService(db).run_suite(
        body.suite_id,
        target_type=body.target_type,
        target_versions=body.target_versions,
        mode=body.mode,
        input_dataset_ref=body.input_dataset_ref,
        prompt_version=body.prompt_version,
        model=body.model,
    )
    return _ok(run.to_dict())


@ev.get("/evaluation-runs/{run_id}")
async def get_evaluation_run(run_id: str, db: AsyncSession = Depends(get_db)):
    run = await EvaluationService(db).get_run(run_id)
    if run is None:
        raise NotFoundError("evaluation run", run_id)
    return _ok(run.to_dict())


@ev.get("/evaluation-runs/{run_id}/failures")
async def get_evaluation_failures(run_id: str, db: AsyncSession = Depends(get_db)):
    return _ok(await EvaluationService(db).get_failures(run_id))


@ev.get("/shadow-actions")
async def list_shadow_actions(
    shadow_type: str | None = None,
    account_id: str | None = None,
    conversation_id: str | None = None,
    min_loss: str | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    rows = await ShadowExecutionService(db).list(
        shadow_type=shadow_type,
        account_id=account_id,
        conversation_id=conversation_id,
        min_loss=min_loss,
        limit=limit,
    )
    return _ok([r.to_dict() for r in rows])


@ev.get("/shadow-actions/{shadow_id}")
async def get_shadow_action(shadow_id: str, db: AsyncSession = Depends(get_db)):
    action = await ShadowExecutionService(db).get(shadow_id)
    if action is None:
        raise NotFoundError("shadow action", shadow_id)
    return _ok(action.to_dict())


AGENT_ROUTERS.append(ev)


# --------------------------------------------------------------------------- #
# Autonomy (§12.12)
# --------------------------------------------------------------------------- #
au = APIRouter(tags=["autonomy"])


@au.get("/autonomy/{account_id}")
async def list_autonomy(account_id: str, db: AsyncSession = Depends(get_db)):
    rows = await AutonomyService(db).list_grants(account_id)
    return _ok([g.to_dict() for g in rows])


@au.post("/autonomy/{account_id}/{capability}/request-upgrade")
async def request_autonomy_upgrade(
    account_id: str, capability: str, body: AutonomyUpgrade, db: AsyncSession = Depends(get_db)
):
    grant = await AutonomyService(db).request_upgrade(
        account_id,
        capability,
        body.target_level,
        evaluation_run_id=body.evaluation_run_id,
        approval_request_id=body.approval_request_id,
        effective_at=body.effective_at,
        expires_at=body.expires_at,
        rollback_conditions=body.rollback_conditions,
        scope=body.scope,
    )
    return _ok(grant.to_dict())


@au.post("/autonomy/{account_id}/{capability}/downgrade")
async def downgrade_autonomy(
    account_id: str, capability: str, body: AutonomyDowngrade, db: AsyncSession = Depends(get_db)
):
    grant = await AutonomyService(db).downgrade(
        account_id, capability, body.trigger, target_level=body.target_level
    )
    return _ok(grant.to_dict())


AGENT_ROUTERS.append(au)


# --------------------------------------------------------------------------- #
# Deployment Candidates (§12.13)
# --------------------------------------------------------------------------- #
dc = APIRouter(tags=["deployment-candidates"])


@dc.get("/deployment-candidates")
async def list_deployment_candidates(
    state: str | None = None, candidate_type: str | None = None, limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    rows = await DeploymentCandidateService(db).list(state=state, candidate_type=candidate_type, limit=limit)
    return _ok([c.to_dict() for c in rows])


@dc.post("/deployment-candidates")
async def create_deployment_candidate(body: DeploymentCandidateCreate, db: AsyncSession = Depends(get_db)):
    cand = await DeploymentCandidateService(db).create(
        body.candidate_type,
        source_ref=body.source_ref,
        source_commit=body.source_commit,
        version=body.version,
        diff_ref=body.diff_ref,
        sbom_ref=body.sbom_ref,
        migration_plan_ref=body.migration_plan_ref,
        rollback_plan_ref=body.rollback_plan_ref,
        security_findings=body.security_findings,
        canary_scope=body.canary_scope,
    )
    return _ok(cand.to_dict())


@dc.get("/deployment-candidates/{candidate_id}")
async def get_deployment_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    cand = await DeploymentCandidateService(db).get(candidate_id)
    if cand is None:
        raise NotFoundError("deployment candidate", candidate_id)
    return _ok(cand.to_dict())


@dc.post("/deployment-candidates/{candidate_id}/validate")
async def validate_deployment_candidate(
    candidate_id: str, body: DeploymentValidate | None = None, db: AsyncSession = Depends(get_db)
):
    cand = await DeploymentCandidateService(db).validate(
        candidate_id, security_findings=body.security_findings if body else None
    )
    return _ok(cand.to_dict())


@dc.post("/deployment-candidates/{candidate_id}/request-approval")
async def request_deployment_approval(
    candidate_id: str, approval_request_id: str, db: AsyncSession = Depends(get_db)
):
    cand = await DeploymentCandidateService(db).request_approval(candidate_id, approval_request_id)
    return _ok(cand.to_dict())


@dc.post("/deployment-candidates/{candidate_id}/canary")
async def canary_deployment_candidate(
    candidate_id: str, canary_scope: dict, db: AsyncSession = Depends(get_db)
):
    cand = await DeploymentCandidateService(db).canary(candidate_id, canary_scope)
    return _ok(cand.to_dict())


@dc.post("/deployment-candidates/{candidate_id}/promote")
async def promote_deployment_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    cand = await DeploymentCandidateService(db).promote(candidate_id)
    return _ok(cand.to_dict())


@dc.post("/deployment-candidates/{candidate_id}/rollback")
async def rollback_deployment_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    cand = await DeploymentCandidateService(db).rollback(candidate_id)
    return _ok(cand.to_dict())


@dc.post("/deployment-candidates/{candidate_id}/reject")
async def reject_deployment_candidate(
    candidate_id: str, reason: str | None = None, db: AsyncSession = Depends(get_db)
):
    cand = await DeploymentCandidateService(db).reject(candidate_id, reason=reason)
    return _ok(cand.to_dict())


AGENT_ROUTERS.append(dc)
