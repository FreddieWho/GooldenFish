"""Agent Operations schemas (spec §11.18-§11.22, §12.10-§12.11)."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


# --- Agent Run ---
class AgentRunCreate(BaseModel):
    task_type: str = Field(..., max_length=64)
    task_version: int = 1
    requested_by: Optional[str] = None
    executor_type: str = "SANDBOX"
    model_info: Optional[dict[str, Any]] = None
    workspace_ref: Optional[str] = None
    risk_level: str = "R0"
    resource_limits: Optional[dict[str, Any]] = None
    network_policy: Optional[dict[str, Any]] = None


class AgentRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task_type: str
    task_version: int
    requested_by: Optional[str]
    executor_type: str
    workspace_ref: Optional[str]
    state: str
    risk_level: str
    resource_limits_jsonb: Optional[dict[str, Any]]
    network_policy_jsonb: Optional[dict[str, Any]]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    failure_reason: Optional[str]
    evidence_bundle_id: Optional[str]
    created_at: datetime


class AgentStepCreate(BaseModel):
    step_type: str
    description: Optional[str] = None
    tool_id: Optional[str] = None
    input: Optional[dict[str, Any]] = None


class AgentStepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    agent_run_id: str
    sequence_no: int
    step_type: str
    description: Optional[str]
    state: str
    tool_id: Optional[str]
    input_jsonb: Optional[dict[str, Any]]
    output_jsonb: Optional[dict[str, Any]]
    exit_code: Optional[int]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]


# --- Tool Registry ---
class ToolRegister(BaseModel):
    tool_id: str = Field(..., max_length=128)
    version: int = 1
    provider: str
    description: Optional[str] = None
    risk_class: str = "R0"
    side_effect: bool = False
    idempotency_required: bool = False
    allowed_autonomy_levels: Optional[list[str]] = None
    approval_policy: Optional[dict[str, Any]] = None
    input_schema: Optional[dict[str, Any]] = None
    output_schema: Optional[dict[str, Any]] = None
    timeout_seconds: int = 30
    enabled: bool = True


class ToolRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tool_id: str
    version: int
    provider: str
    description: Optional[str]
    risk_class: str
    side_effect: bool
    idempotency_required: bool
    allowed_autonomy_levels_jsonb: Optional[list[str]]
    approval_policy_jsonb: Optional[dict[str, Any]]
    timeout_seconds: int
    enabled: bool


class ToolInvokeRequest(BaseModel):
    tool_id: str
    version: Optional[int] = None
    actor_type: str = "AI"
    actor_id: Optional[str] = None
    account_id: Optional[str] = None
    agent_run_id: Optional[str] = None
    autonomy_level: Optional[str] = None
    capability: Optional[str] = None
    idempotency_key: Optional[str] = None
    input: dict[str, Any] = Field(default_factory=dict)


class ToolInvocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tool_registry_id: str
    agent_run_id: Optional[str]
    actor_type: str
    actor_id: Optional[str]
    account_id: Optional[str]
    approval_request_id: Optional[str]
    idempotency_key: Optional[str]
    input_jsonb: Optional[dict[str, Any]]
    output_jsonb: Optional[dict[str, Any]]
    state: str
    risk_decision_jsonb: Optional[dict[str, Any]]


# --- Approval ---
class ApprovalCreate(BaseModel):
    request_type: str
    risk_class: str
    resource_type: Optional[str] = None
    resource_id: Optional[str] = None
    requested_by: Optional[str] = None
    requested_action: Optional[dict[str, Any]] = None
    evidence_refs: Optional[list[str]] = None
    required_approvals: int = 1
    ttl_seconds: int = 3600


class ApprovalDecision(BaseModel):
    actor_id: str
    reason: Optional[str] = None
    strong_auth_verified: bool = False


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    request_type: str
    risk_class: str
    resource_type: Optional[str]
    resource_id: Optional[str]
    requested_by: Optional[str]
    requested_action_jsonb: Optional[dict[str, Any]]
    status: str
    required_approvals: int
    expires_at: Optional[datetime]
    approved_by_jsonb: Optional[list[str]]
    rejected_by: Optional[str]
    decision_reason: Optional[str]
    created_at: datetime
    decided_at: Optional[datetime]


# --- Evidence ---
class EvidenceBundleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    storage_ref: str
    manifest_hash: Optional[str]
    completeness_status: str
    sensitive_data_scan_status: str
    attestation_jsonb: Optional[dict[str, Any]]
    created_at: datetime


class ValidationRequest(BaseModel):
    """Agent submits VALIDATION_REQUESTED; only the validator can grant success."""

    artifacts: dict[str, Any] = Field(default_factory=dict)
    notes: Optional[str] = None


class ValidationReport(BaseModel):
    passed: bool
    checks: list[dict[str, Any]]
    failures: list[str]
    evidence_bundle_id: Optional[str] = None


# === Evaluation (§9.17, §11.23, §11.24, §12.12) ===
class EvaluationSuiteCreate(BaseModel):
    name: str = Field(..., max_length=128)
    version: int = 1
    scope: str = "reply"
    description: Optional[str] = None
    cases: list[dict[str, Any]] = Field(default_factory=list)
    hard_failure_policy: Optional[dict[str, Any]] = None
    created_by: Optional[str] = None


class EvaluationSuiteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    version: int
    scope: str
    description: Optional[str]
    cases_jsonb: dict[str, Any]
    hard_failure_policy_jsonb: dict[str, Any]
    status: str
    created_by: Optional[str]
    created_at: datetime
    published_at: Optional[datetime]


class EvaluationRunCreate(BaseModel):
    suite_id: str
    target_type: str = "PROMPT"
    target_versions: Optional[dict[str, Any]] = None
    mode: str = "SHADOW"
    input_dataset_ref: Optional[str] = None
    prompt_version: Optional[str] = None
    model: Optional[str] = None


class EvaluationRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    suite_id: str
    target_type: str
    target_versions_jsonb: dict[str, Any]
    mode: str
    input_dataset_ref: Optional[str]
    state: str
    summary_jsonb: dict[str, Any]
    hard_fail_count: int
    soft_fail_count: int
    infra_fail_count: int
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    evidence_bundle_id: Optional[str]


# === Shadow (§9.16, §11.25, §12.12) ===
class ShadowRecord(BaseModel):
    shadow_type: str = "REPLY_SHADOW"
    account_id: Optional[str] = None
    source_event_id: Optional[str] = None
    conversation_id: Optional[str] = None
    order_id: Optional[str] = None
    item_id: Optional[str] = None
    facts_snapshot: Optional[dict[str, Any]] = None
    proposed_action: Optional[dict[str, Any]] = None
    policy_result: Optional[dict[str, Any]] = None
    approval_request_id: Optional[str] = None


class ShadowCompare(BaseModel):
    human_actual_action: Optional[dict[str, Any]] = None
    final_outcome: Optional[dict[str, Any]] = None


class ShadowActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    shadow_type: str
    account_id: Optional[str]
    source_event_id: Optional[str]
    conversation_id: Optional[str]
    order_id: Optional[str]
    item_id: Optional[str]
    facts_snapshot_jsonb: dict[str, Any]
    proposed_action_jsonb: dict[str, Any]
    policy_result_jsonb: dict[str, Any]
    human_actual_action_jsonb: Optional[dict[str, Any]]
    final_outcome_jsonb: Optional[dict[str, Any]]
    comparison_jsonb: Optional[dict[str, Any]]
    potential_loss_level: str
    created_at: datetime
    evaluated_at: Optional[datetime]


# === Autonomy (§9.15, §11.26, §12.12) ===
class AutonomyUpgrade(BaseModel):
    target_level: str
    evaluation_run_id: str
    approval_request_id: Optional[str] = None
    effective_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    rollback_conditions: Optional[dict[str, Any]] = None
    scope: Optional[dict[str, Any]] = None


class AutonomyDowngrade(BaseModel):
    trigger: str
    target_level: Optional[str] = None


class AutonomyGrantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    capability: str
    current_level: str
    scope_jsonb: dict[str, Any]
    evaluation_run_id: Optional[str]
    approval_request_id: Optional[str]
    effective_at: Optional[datetime]
    expires_at: Optional[datetime]
    rollback_conditions_jsonb: dict[str, Any]
    created_at: datetime
    updated_at: datetime


# === Deployment Candidates (§9.18, §11.28, §12.13) ===
class DeploymentCandidateCreate(BaseModel):
    candidate_type: str = "CODE"
    source_ref: Optional[str] = None
    source_commit: Optional[str] = None
    version: Optional[str] = None
    diff_ref: Optional[str] = None
    sbom_ref: Optional[str] = None
    migration_plan_ref: Optional[str] = None
    rollback_plan_ref: Optional[str] = None
    security_findings: Optional[dict[str, Any]] = None
    canary_scope: Optional[dict[str, Any]] = None


class DeploymentValidate(BaseModel):
    security_findings: Optional[dict[str, Any]] = None


class DeploymentCandidateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    candidate_type: str
    source_ref: Optional[str]
    source_commit: Optional[str]
    version: Optional[str]
    state: str
    diff_ref: Optional[str]
    sbom_ref: Optional[str]
    migration_plan_ref: Optional[str]
    rollback_plan_ref: Optional[str]
    evaluation_run_id: Optional[str]
    security_findings_jsonb: dict[str, Any]
    approval_request_id: Optional[str]
    canary_scope_jsonb: dict[str, Any]
    created_at: datetime
    promoted_at: Optional[datetime]
    rolled_back_at: Optional[datetime]
