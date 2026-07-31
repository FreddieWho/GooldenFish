/**
 * Typed wrappers for every XACP control-plane endpoint (spec §12).
 * Grouped by domain so views import one namespace, e.g. ``api.orders.list()``.
 */
import { get, getWithMeta, patch, post, postIdempotent } from './client'
import type {
  Account,
  AdapterInfo,
  AgentRun,
  AgentStep,
  AlertRecord,
  ApprovalRequest,
  AuditLog,
  AutonomyGrant,
  Conversation,
  DeploymentCandidate,
  EvaluationRun,
  EvaluationSuite,
  FaultInjection,
  Incident,
  Item,
  ItemOperation,
  Message,
  MetricsSummary,
  Order,
  OrderStateHistory,
  Policy,
  RawEvent,
  ReconciliationException,
  ShadowAction,
  ToolDef,
  ToolInvocation,
} from './types'

const q = (params: Record<string, unknown>) => ({ params })

// === §12.1 Accounts ===
export const accounts = {
  list: () => get<Account[]>('/accounts'),
  get: (id: string) => get<Account>(`/accounts/${id}`),
  create: (body: Record<string, unknown>) => post<Account>('/accounts', body),
  update: (id: string, body: Record<string, unknown>) => patch<Account>(`/accounts/${id}`, body),
  health: (id: string) => get<Record<string, unknown>>(`/accounts/${id}/health`),
  importCookie: (id: string, body: Record<string, unknown>) =>
    post<unknown>(`/accounts/${id}/auth/import-cookie`, body),
  start: (id: string) => post<Account>(`/accounts/${id}/start`),
  pause: (id: string) => post<Account>(`/accounts/${id}/pause`),
  readOnly: (id: string) => post<Account>(`/accounts/${id}/read-only`),
  circuitOpen: (id: string, body?: Record<string, unknown>) => post<unknown>(`/accounts/${id}/circuit/open`, body),
  circuitHalfOpen: (id: string) => post<unknown>(`/accounts/${id}/circuit/half-open`),
  circuitClose: (id: string) => post<unknown>(`/accounts/${id}/circuit/close`),
}

// === §12.2 Items ===
export const items = {
  list: (accountId?: string, state?: string) => get<Item[]>('/items', q({ account_id: accountId, state })),
  get: (id: string) => get<Item>(`/items/${id}`),
  createDraft: (body: Record<string, unknown>) => post<Item>('/items/drafts', body),
  update: (id: string, body: Record<string, unknown>) => patch<Item>(`/items/${id}`, body),
  validate: (id: string) => post<Record<string, unknown>>(`/items/${id}/validate`),
  dryRun: (id: string) => post<Record<string, unknown>>(`/items/${id}/dry-run`),
  publish: (id: string) => postIdempotent<Item>(`/items/${id}/publish`),
  unpublish: (id: string) => postIdempotent<Item>(`/items/${id}/unpublish`),
  sync: (id: string) => post<Item>(`/items/${id}/sync`),
  operations: (id: string) => get<ItemOperation[]>(`/items/${id}/operations`),
}

// === §12.3 Conversations & messages ===
export const conversations = {
  list: (accountId?: string, mode?: string) =>
    get<Conversation[]>('/conversations', q({ account_id: accountId, mode })),
  get: (id: string) => get<Conversation>(`/conversations/${id}`),
  create: (body: Record<string, unknown>) => post<Conversation>('/conversations', body),
  messages: (id: string, limit = 100) => get<Message[]>(`/conversations/${id}/messages`, q({ limit })),
  send: (id: string, body: Record<string, unknown>) =>
    postIdempotent<Message>(`/conversations/${id}/messages`, body),
  takeover: (id: string) => post<Conversation>(`/conversations/${id}/takeover`),
  resumeAi: (id: string) => post<Conversation>(`/conversations/${id}/resume-ai`),
  pause: (id: string) => post<Conversation>(`/conversations/${id}/pause`),
}

// === §12.4 Orders ===
export const orders = {
  list: (accountId: string, state?: string) => get<Order[]>('/orders', q({ account_id: accountId, state })),
  get: (id: string) => get<Order>(`/orders/${id}`),
  sync: (id: string) => post<Order>(`/orders/${id}/sync`),
  history: (id: string) => get<OrderStateHistory[]>(`/orders/${id}/history`),
  testFulfill: (id: string) => postIdempotent<Record<string, unknown>>(`/orders/${id}/test-fulfill`),
  manualReconcile: (id: string, platformState?: string) =>
    post<{ order: Order; exception: ReconciliationException | null }>(
      `/orders/${id}/manual-reconcile`,
      undefined,
      q({ platform_state: platformState }),
    ),
}

// === §12.5 Policies ===
export const policies = {
  list: (accountId: string) => get<Policy[]>('/policies', q({ account_id: accountId })),
  get: (id: string) => get<Policy>(`/policies/${id}`),
  createDraft: (accountId: string, policy: Record<string, unknown>, createdBy = 'operator') =>
    post<Policy>('/policies', { account_id: accountId, policy, created_by: createdBy }),
  validate: (id: string) => post<{ ok: boolean; errors: string[] }>(`/policies/${id}/validate`),
  publish: (id: string) => post<Policy>(`/policies/${id}/publish`),
}

// === §12.6 Incidents ===
export const incidents = {
  list: (severity?: string, status?: string, accountId?: string) =>
    get<Incident[]>('/incidents', q({ severity, status, account_id: accountId })),
  get: (id: string) => get<Incident>(`/incidents/${id}`),
  create: (body: Record<string, unknown>) => post<Incident>('/incidents', body),
  assign: (id: string, assignee: string) => post<Incident>(`/incidents/${id}/assign`, { assignee }),
  acknowledge: (id: string) => post<Incident>(`/incidents/${id}/acknowledge`),
  resolve: (id: string, resolution = '') => post<Incident>(`/incidents/${id}/resolve`, { resolution }),
  reopen: (id: string) => post<Incident>(`/incidents/${id}/reopen`),
}

// === §12.7 Events / audit / adapters / metrics ===
export const events = {
  list: (accountId?: string, state?: string, limit = 100) =>
    get<RawEvent[]>('/events', q({ account_id: accountId, state, limit })),
  get: (id: string) => get<RawEvent>(`/events/${id}`),
  reprocess: (id: string) => post<RawEvent>(`/events/${id}/reprocess`),
}

export const audit = {
  list: (params: Record<string, unknown> = {}) => get<AuditLog[]>('/audit', q(params)),
}

export const adapters = {
  /** Returns registered adapter type names, e.g. ``["mock", "playwright"]``. */
  list: () => get<string[]>('/adapters'),
  get: (id: string) => get<AdapterInfo>(`/adapters/${id}`),
  health: (id: string) => get<AdapterInfo>(`/adapters/${id}/health`),
}

export const metrics = {
  summary: () => get<MetricsSummary>('/metrics/summary'),
}

// === §12.10 Agent runs ===
export const agentRuns = {
  list: (state?: string, taskType?: string, limit = 50) =>
    get<AgentRun[]>('/agent-runs', q({ state, task_type: taskType, limit })),
  get: (id: string) => get<AgentRun>(`/agent-runs/${id}`),
  create: (body: Record<string, unknown>) => post<AgentRun>('/agent-runs', body),
  plan: (id: string) => post<AgentRun>(`/agent-runs/${id}/plan`),
  provision: (id: string) => post<AgentRun>(`/agent-runs/${id}/provision`),
  start: (id: string) => post<AgentRun>(`/agent-runs/${id}/start`),
  pause: (id: string) => post<AgentRun>(`/agent-runs/${id}/pause`),
  resume: (id: string) => post<AgentRun>(`/agent-runs/${id}/resume`),
  cancel: (id: string) => post<AgentRun>(`/agent-runs/${id}/cancel`),
  steps: (id: string) => get<AgentStep[]>(`/agent-runs/${id}/steps`),
  addStep: (id: string, body: Record<string, unknown>) => post<AgentStep>(`/agent-runs/${id}/steps`, body),
  invocations: (id: string) => get<ToolInvocation[]>(`/agent-runs/${id}/invocations`),
  artifacts: (id: string) => get<unknown[]>(`/agent-runs/${id}/artifacts`),
  evidence: (id: string) => get<Record<string, unknown>>(`/agent-runs/${id}/evidence`),
  requestValidation: (id: string) => post<AgentRun>(`/agent-runs/${id}/request-validation`),
  validate: (id: string) => post<Record<string, unknown>>(`/agent-runs/${id}/validate`),
}

// === §12.11 Tools & approvals ===
export const tools = {
  list: (riskClass?: string, enabled?: boolean) =>
    get<ToolDef[]>('/tools', q({ risk_class: riskClass, enabled })),
  get: (id: string, version?: number) => get<ToolDef>(`/tools/${id}`, q({ version })),
  register: (body: Record<string, unknown>) => post<ToolDef>('/tools', body),
  dryRun: (id: string, input: Record<string, unknown>, autonomyLevel = 'L1') =>
    post<Record<string, unknown>>(`/tools/${id}/dry-run`, input, q({ autonomy_level: autonomyLevel })),
  invoke: (id: string, body: Record<string, unknown>) => postIdempotent<ToolInvocation>(`/tools/${id}/invoke`, body),
}

export const approvals = {
  list: (status?: string, riskClass?: string, limit = 50) =>
    get<ApprovalRequest[]>('/approvals', q({ status, risk_class: riskClass, limit })),
  get: (id: string) => get<ApprovalRequest>(`/approvals/${id}`),
  create: (body: Record<string, unknown>) => post<ApprovalRequest>('/approvals', body),
  approve: (id: string, body: Record<string, unknown>) => post<ApprovalRequest>(`/approvals/${id}/approve`, body),
  reject: (id: string, body: Record<string, unknown>) => post<ApprovalRequest>(`/approvals/${id}/reject`, body),
  revoke: (id: string, body: Record<string, unknown>) => post<ApprovalRequest>(`/approvals/${id}/revoke`, body),
}

export const gates = {
  gate0: () => getWithMeta<Record<string, unknown>>('/gates/gate0'),
}

// === §12.12 Evaluation / shadow ===
export const evaluation = {
  listSuites: (scope?: string, status?: string, limit = 50) =>
    get<EvaluationSuite[]>('/evaluation-suites', q({ scope, status, limit })),
  getSuite: (id: string) => get<EvaluationSuite>(`/evaluation-suites/${id}`),
  createSuite: (body: Record<string, unknown>) => post<EvaluationSuite>('/evaluation-suites', body),
  publishSuite: (id: string) => post<EvaluationSuite>(`/evaluation-suites/${id}/publish`),
  run: (body: Record<string, unknown>) => post<EvaluationRun>('/evaluation-runs', body),
  getRun: (id: string) => get<EvaluationRun>(`/evaluation-runs/${id}`),
  failures: (id: string) => get<unknown[]>(`/evaluation-runs/${id}/failures`),
}

export const shadow = {
  list: (params: Record<string, unknown> = {}) => get<ShadowAction[]>('/shadow-actions', q(params)),
  get: (id: string) => get<ShadowAction>(`/shadow-actions/${id}`),
}

// === §12.12 Autonomy ===
export const autonomy = {
  list: (accountId: string) => get<AutonomyGrant[]>(`/autonomy/${accountId}`),
  requestUpgrade: (accountId: string, capability: string, body: Record<string, unknown>) =>
    post<AutonomyGrant>(`/autonomy/${accountId}/${capability}/request-upgrade`, body),
  downgrade: (accountId: string, capability: string, body: Record<string, unknown>) =>
    post<AutonomyGrant>(`/autonomy/${accountId}/${capability}/downgrade`, body),
}

// === §12.13 Deployment ===
export const deployment = {
  list: (state?: string, candidateType?: string, limit = 50) =>
    get<DeploymentCandidate[]>('/deployment-candidates', q({ state, candidate_type: candidateType, limit })),
  get: (id: string) => get<DeploymentCandidate>(`/deployment-candidates/${id}`),
  create: (body: Record<string, unknown>) => post<DeploymentCandidate>('/deployment-candidates', body),
  validate: (id: string, body?: Record<string, unknown>) =>
    post<DeploymentCandidate>(`/deployment-candidates/${id}/validate`, body ?? { security_findings: null }),
  requestApproval: (id: string, approvalRequestId: string) =>
    post<DeploymentCandidate>(
      `/deployment-candidates/${id}/request-approval`,
      undefined,
      q({ approval_request_id: approvalRequestId }),
    ),
  canary: (id: string, scope: Record<string, unknown>) =>
    post<DeploymentCandidate>(`/deployment-candidates/${id}/canary`, scope),
  promote: (id: string) => post<DeploymentCandidate>(`/deployment-candidates/${id}/promote`),
  rollback: (id: string) => post<DeploymentCandidate>(`/deployment-candidates/${id}/rollback`),
  reject: (id: string, reason?: string) =>
    post<DeploymentCandidate>(`/deployment-candidates/${id}/reject`, undefined, q({ reason })),
}

// === §9.11 / §17.3 / §18.7 Reliability ===
export const reconciliation = {
  run: (accountId: string, platformOrders: Record<string, unknown>[]) =>
    post<ReconciliationException[]>('/reconciliation/run', {
      account_id: accountId,
      platform_orders: platformOrders,
    }),
  exceptions: (accountId?: string, resolved?: boolean) =>
    get<ReconciliationException[]>('/reconciliation/exceptions', q({ account_id: accountId, resolved })),
  resolve: (id: string, note?: string) =>
    post<ReconciliationException>(`/reconciliation/exceptions/${id}/resolve`, undefined, q({ note })),
}

export const alerts = {
  list: (severity?: string, status?: string) => get<AlertRecord[]>('/alerts', q({ severity, status })),
  test: (body: Record<string, unknown>) => post<AlertRecord[]>('/alerts/test', body),
}

export const faults = {
  list: (activeOnly = true, faultType?: string) =>
    get<FaultInjection[]>('/faults', q({ active_only: activeOnly, fault_type: faultType })),
  inject: (body: Record<string, unknown>) => post<FaultInjection>('/faults', body),
  revoke: (id: string) => post<FaultInjection>(`/faults/${id}/revoke`),
  expireDue: () => post<{ expired: number }>('/faults/expire-due'),
}

export const api = {
  accounts,
  items,
  conversations,
  orders,
  policies,
  incidents,
  events,
  audit,
  adapters,
  metrics,
  agentRuns,
  tools,
  approvals,
  gates,
  evaluation,
  shadow,
  autonomy,
  deployment,
  reconciliation,
  alerts,
  faults,
}

export default api
