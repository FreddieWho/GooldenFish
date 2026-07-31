/** Domain types mirroring the backend ORM ``to_dict()`` payloads (spec §11). */

export interface Account {
  id: string
  name: string
  platform_user_id: string | null
  adapter_type: string
  adapter_account_ref: string | null
  status: string
  automation_enabled: boolean
  write_enabled: boolean
  browser_profile_path: string | null
  last_health_at: string | null
  last_event_at: string | null
  last_error_jsonb: Record<string, unknown> | null
  risk_metadata_jsonb: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export interface Item {
  id: string
  account_id: string
  platform_item_id: string | null
  title: string
  description: string | null
  price: number | null
  state: string
  is_test_item: boolean
  images_jsonb?: unknown
  created_at: string
  updated_at: string
}

export interface ItemOperation {
  id: string
  item_id: string
  operation: string
  result: string
  detail?: string | null
  created_at: string
}

export interface Conversation {
  id: string
  account_id: string
  platform_conversation_id: string | null
  buyer_platform_id: string | null
  item_id: string | null
  order_id: string | null
  mode: string
  last_message_at: string | null
  created_at: string
  updated_at: string
}

export interface Message {
  id: string
  conversation_id: string
  direction: string
  sender_type: string
  content: string | null
  platform_message_id: string | null
  source_event_id: string | null
  ai_decision_id: string | null
  created_at: string
}

export interface Order {
  id: string
  account_id: string
  platform_order_id: string | null
  platform_item_id: string | null
  buyer_platform_id: string | null
  state: string
  platform_state: string | null
  amount: number | null
  currency: string
  paid_at: string | null
  fulfilled_at: string | null
  refund_state: string | null
  last_synced_at: string | null
  created_at: string
  updated_at: string
}

export interface OrderStateHistory {
  id: string
  order_id: string
  from_state: string | null
  to_state: string
  reason: string | null
  source_event_id: string | null
  actor_type: string
  created_at: string
}

export interface Policy {
  id: string
  account_id: string
  version: number
  status: string
  policy_jsonb: Record<string, unknown>
  created_by: string | null
  created_at: string
  updated_at?: string
  published_at: string | null
}

export interface Incident {
  id: string
  severity: string
  type: string
  account_id: string | null
  conversation_id: string | null
  order_id: string | null
  item_id: string | null
  status: string
  title: string
  details_jsonb: Record<string, unknown> | null
  assigned_to: string | null
  acknowledged_at: string | null
  resolved_at: string | null
  created_at: string
  updated_at: string
}

export interface RawEvent {
  id: string
  account_id: string | null
  adapter_type: string | null
  event_type: string
  state: string
  dedupe_key: string | null
  payload_jsonb: Record<string, unknown> | null
  error: string | null
  created_at: string
}

export interface AuditLog {
  id: string
  actor_type: string
  actor_id: string | null
  action: string
  target_type: string | null
  target_id: string | null
  result: string
  detail_jsonb: Record<string, unknown> | null
  created_at: string
}

/** ``GET /adapters/{id}`` — capability matrix keyed by adapter method name. */
export interface AdapterInfo {
  adapter_type: string
  capabilities: Record<string, boolean>
}

// --- Agent Operations Plane (§11.18-§11.28) ---
export interface AgentRun {
  id: string
  task_type: string
  task_version: number
  requested_by: string | null
  executor_type: string
  model_info_jsonb: Record<string, unknown> | null
  workspace_ref: string | null
  state: string
  risk_level: string
  resource_limits_jsonb: Record<string, unknown> | null
  network_policy_jsonb: Record<string, unknown> | null
  started_at: string | null
  completed_at: string | null
  failure_reason: string | null
  evidence_bundle_id: string | null
  created_at: string
  updated_at: string
}

export interface AgentStep {
  id: string
  agent_run_id: string
  sequence_no: number
  step_type: string
  description: string | null
  state: string
  tool_id: string | null
  input_jsonb: Record<string, unknown> | null
  output_jsonb: Record<string, unknown> | null
  exit_code: number | null
  started_at: string | null
  completed_at: string | null
}

export interface ToolInvocation {
  id: string
  tool_registry_id: string | null
  agent_run_id: string | null
  actor_type: string | null
  actor_id: string | null
  account_id: string | null
  approval_request_id: string | null
  idempotency_key: string | null
  input_jsonb: Record<string, unknown> | null
  output_jsonb: Record<string, unknown> | null
  state: string
  risk_decision_jsonb: Record<string, unknown> | null
  started_at: string | null
  completed_at: string | null
}

export interface ToolDef {
  id: string
  tool_id: string
  version: number
  provider: string
  description: string | null
  risk_class: string
  side_effect: boolean
  idempotency_required: boolean
  allowed_autonomy_levels_jsonb: string[] | null
  approval_policy_jsonb: Record<string, unknown> | null
  input_schema_jsonb: Record<string, unknown> | null
  output_schema_jsonb: Record<string, unknown> | null
  timeout_seconds: number
  enabled: boolean
}

export interface ApprovalRequest {
  id: string
  request_type: string
  risk_class: string
  resource_type: string | null
  resource_id: string | null
  requested_by: string | null
  requested_action_jsonb: Record<string, unknown> | null
  evidence_refs_jsonb: unknown[] | null
  status: string
  required_approvals: number
  expires_at: string | null
  approved_by_jsonb: unknown[] | null
  rejected_by: string | null
  decision_reason: string | null
  created_at: string
  decided_at: string | null
}

export interface EvaluationSuite {
  id: string
  name: string
  version: number
  scope: string
  description: string | null
  cases_jsonb: unknown
  hard_failure_policy_jsonb: Record<string, unknown>
  status: string
  created_by: string | null
  created_at: string
  published_at: string | null
}

export interface EvaluationRun {
  id: string
  suite_id: string
  target_type: string
  target_versions_jsonb: Record<string, unknown>
  mode: string
  input_dataset_ref: string | null
  state: string
  summary_jsonb: Record<string, unknown>
  hard_fail_count: number
  soft_fail_count: number
  infra_fail_count: number
  started_at: string | null
  completed_at: string | null
  evidence_bundle_id: string | null
}

export interface ShadowAction {
  id: string
  shadow_type: string
  account_id: string | null
  source_event_id: string | null
  conversation_id: string | null
  order_id: string | null
  item_id: string | null
  facts_snapshot_jsonb: Record<string, unknown>
  proposed_action_jsonb: Record<string, unknown>
  policy_result_jsonb: Record<string, unknown>
  human_actual_action_jsonb: Record<string, unknown> | null
  final_outcome_jsonb: Record<string, unknown> | null
  comparison_jsonb: Record<string, unknown> | null
  potential_loss_level: string | null
  created_at: string
  evaluated_at: string | null
}

export interface AutonomyGrant {
  id: string
  account_id: string
  capability: string
  current_level: string
  scope_jsonb: Record<string, unknown>
  evaluation_run_id: string | null
  approval_request_id: string | null
  effective_at: string | null
  expires_at: string | null
  rollback_conditions_jsonb: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface DeploymentCandidate {
  id: string
  candidate_type: string
  source_ref: string | null
  source_commit: string | null
  version: string | null
  state: string
  diff_ref: string | null
  sbom_ref: string | null
  migration_plan_ref: string | null
  rollback_plan_ref: string | null
  evaluation_run_id: string | null
  security_findings_jsonb: Record<string, unknown>
  approval_request_id: string | null
  canary_scope_jsonb: Record<string, unknown>
  created_at: string
  promoted_at: string | null
  rolled_back_at: string | null
}

// --- Reliability plane (§9.11, §17.3, §18.7) ---
export interface ReconciliationException {
  id: string
  account_id: string
  exception_type: string
  entity_type: string
  entity_id: string
  local_state: string | null
  platform_state: string | null
  detail: string | null
  resolved: boolean
  detected_at: string
  resolved_at: string | null
}

export interface AlertRecord {
  id: string
  severity: string
  channel: string
  title: string
  body: string
  target: string | null
  status: string
  error: string | null
  created_at: string
  sent_at: string | null
}

export interface FaultInjection {
  id: string
  fault_type: string
  target: string | null
  scope: string
  account_id: string | null
  active: boolean
  config_jsonb: Record<string, unknown>
  created_by: string | null
  created_at: string
  expires_at: string | null
  revoked_at: string | null
}

export interface MetricsSummary {
  accounts: number
  orders: number
  incidents: number
  [k: string]: unknown
}
