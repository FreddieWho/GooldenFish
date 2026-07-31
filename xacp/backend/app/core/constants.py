"""Application-wide constants and enumerations."""

from enum import Enum


# === Account Status ===
class AccountStatus(str, Enum):
    DISABLED = "DISABLED"
    STARTING = "STARTING"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    READ_ONLY = "READ_ONLY"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    RISK_BLOCKED = "RISK_BLOCKED"
    PAUSED = "PAUSED"
    ERROR = "ERROR"


# === Event Status ===
class EventStatus(str, Enum):
    RECEIVED = "RECEIVED"
    PERSISTED = "PERSISTED"
    PARSED = "PARSED"
    DISPATCHED = "DISPATCHED"
    PROCESSED = "PROCESSED"
    IGNORED = "IGNORED"
    FAILED = "FAILED"
    DEAD_LETTER = "DEAD_LETTER"


# === Item Status ===
class ItemStatus(str, Enum):
    DRAFT = "DRAFT"
    VALIDATING = "VALIDATING"
    READY = "READY"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    UPDATING = "UPDATING"
    UNPUBLISHING = "UNPUBLISHING"
    UNPUBLISHED = "UNPUBLISHED"
    FAILED = "FAILED"
    RISK_BLOCKED = "RISK_BLOCKED"


# === Conversation Mode ===
class ConversationMode(str, Enum):
    AI_ACTIVE = "AI_ACTIVE"
    RULE_ONLY = "RULE_ONLY"
    HUMAN_ACTIVE = "HUMAN_ACTIVE"
    PAUSED = "PAUSED"
    CLOSED = "CLOSED"


# === Order State ===
class OrderState(str, Enum):
    DISCOVERED = "DISCOVERED"
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PAID = "PAID"
    PENDING_FULFILLMENT = "PENDING_FULFILLMENT"
    FULFILLING = "FULFILLING"
    FULFILLED = "FULFILLED"
    COMPLETED = "COMPLETED"
    REFUND_REQUESTED = "REFUND_REQUESTED"
    REFUNDING = "REFUNDING"
    REFUNDED = "REFUNDED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


# === Fulfillment State ===
class FulfillmentState(str, Enum):
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    ELIGIBLE = "ELIGIBLE"
    RESERVED = "RESERVED"
    SENDING = "SENDING"
    SENT = "SENT"
    CONFIRMED = "CONFIRMED"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_FINAL = "FAILED_FINAL"
    BLOCKED = "BLOCKED"


# === Circuit Breaker ===
class CircuitScope(str, Enum):
    GLOBAL = "GLOBAL"
    ACCOUNT = "ACCOUNT"
    CAPABILITY = "CAPABILITY"


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"
    MANUAL_HOLD = "MANUAL_HOLD"


# === Incident ===
class IncidentSeverity(str, Enum):
    P0 = "P0"  # Critical: wrong fulfillment, unauth delivery, leak
    P1 = "P1"  # High: auth/risk, order conflict, delivery failure
    P2 = "P2"  # Medium: missed messages, adapter degraded, low AI confidence
    P3 = "P3"  # Low: sync failure, non-critical data missing


class IncidentStatus(str, Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    ASSIGNED = "ASSIGNED"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"
    REOPENED = "REOPENED"


# === Adapter Error Types ===
class AdapterErrorType(str, Enum):
    AUTH_REQUIRED = "AUTH_REQUIRED"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    RISK_CONTROL = "RISK_CONTROL"
    RATE_LIMITED = "RATE_LIMITED"
    NETWORK_ERROR = "NETWORK_ERROR"
    PROTOCOL_CHANGED = "PROTOCOL_CHANGED"
    SELECTOR_CHANGED = "SELECTOR_CHANGED"
    PLATFORM_REJECTED = "PLATFORM_REJECTED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    UNKNOWN = "UNKNOWN"


# === AI Intent ===
class AIIntent(str, Enum):
    GREETING = "GREETING"
    PRODUCT_QUESTION = "PRODUCT_QUESTION"
    COMPATIBILITY = "COMPATIBILITY"
    INSTALLATION = "INSTALLATION"
    PRICE_INQUIRY = "PRICE_INQUIRY"
    NEGOTIATION = "NEGOTIATION"
    PAYMENT_STATUS = "PAYMENT_STATUS"
    DELIVERY_STATUS = "DELIVERY_STATUS"
    TECH_SUPPORT = "TECH_SUPPORT"
    REFUND_REQUEST = "REFUND_REQUEST"
    COMPLAINT = "COMPLAINT"
    LEGAL_OR_LICENSE = "LEGAL_OR_LICENSE"
    ABUSE = "ABUSE"
    UNKNOWN = "UNKNOWN"


# === User Roles ===
class UserRole(str, Enum):
    OWNER = "OWNER"
    OPERATOR = "OPERATOR"
    AUDITOR = "AUDITOR"


# === Audit / Outbox ===
class OutboxState(str, Enum):
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    EXECUTING = "EXECUTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_FINAL = "FAILED_FINAL"
    BLOCKED_BY_CIRCUIT = "BLOCKED_BY_CIRCUIT"


class ActorType(str, Enum):
    SYSTEM = "SYSTEM"
    USER = "USER"
    AI = "AI"
    ADAPTER = "ADAPTER"
    SCHEDULER = "SCHEDULER"


# === Message Direction ===
class MessageDirection(str, Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


class MessageSenderType(str, Enum):
    BUYER = "BUYER"
    SELLER = "SELLER"
    SYSTEM = "SYSTEM"
    AI = "AI"


class MessageContentType(str, Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    SYSTEM = "SYSTEM"


# =====================================================================
# Agent Operations Plane (spec §9.13 - §9.18)
# =====================================================================


# === Agent Run (§9.13) ===
class AgentRunState(str, Enum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PROVISIONING = "PROVISIONING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    VALIDATING = "VALIDATING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    QUARANTINED = "QUARANTINED"


class AgentStepState(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class AgentStepType(str, Enum):
    PLAN = "PLAN"
    SHELL = "SHELL"
    GIT = "GIT"
    FILE_EDIT = "FILE_EDIT"
    TEST = "TEST"
    TOOL_CALL = "TOOL_CALL"
    ANALYSIS = "ANALYSIS"
    VALIDATION = "VALIDATION"


# === Tool Registry (§9.14) ===
class RiskClass(str, Enum):
    R0 = "R0"  # local read-only
    R1 = "R1"  # platform read-only
    R2 = "R2"  # reversible / low-impact write
    R3 = "R3"  # trade or public-content write
    R4 = "R4"  # high-risk business op
    R5 = "R5"  # system-level op


class ApprovalPolicy(str, Enum):
    AUTO = "auto"
    CONDITIONAL = "conditional"
    REQUIRED = "required"
    DUAL = "dual"
    FORBIDDEN = "forbidden"


class ToolInvocationState(str, Enum):
    REQUESTED = "REQUESTED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    EXECUTING = "EXECUTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


# risk decision emitted by the tool gateway
class RiskDecision(str, Enum):
    AUTO = "AUTO"  # execute immediately
    DRAFT = "DRAFT"  # produce a draft only, never execute
    APPROVAL = "APPROVAL"  # single approval required
    DUAL_APPROVAL = "DUAL_APPROVAL"  # two distinct approvers required
    CONDITIONAL_AUTO = "CONDITIONAL_AUTO"  # auto if extra conditions hold
    STRICT_ALLOWLIST = "STRICT_ALLOWLIST"  # auto only for allowlisted resources
    LIMITED_AUTO = "LIMITED_AUTO"  # auto only after long-term gate
    FORBIDDEN = "FORBIDDEN"  # never allowed at this autonomy level


# === Approval (§9.14, §11.22) ===
class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


# === Autonomy (§9.15) ===
class AutonomyLevel(str, Enum):
    L0 = "L0"  # off
    L1 = "L1"  # observe only
    L2 = "L2"  # draft / suggest
    L3 = "L3"  # execute with approval
    L4 = "L4"  # conditional auto
    L5 = "L5"  # broad auto


AUTONOMY_ORDER = ["L0", "L1", "L2", "L3", "L4", "L5"]


class Capability(str, Enum):
    MESSAGE_READ = "message_read"
    MESSAGE_REPLY = "message_reply"
    ITEM_READ = "item_read"
    ITEM_PUBLISH = "item_publish"
    ITEM_UPDATE = "item_update"
    PRICE_UPDATE = "price_update"
    ORDER_READ = "order_read"
    TEST_FULFILLMENT = "test_fulfillment"
    REFUND_HANDLING = "refund_handling"
    ACCOUNT_RECOVERY = "account_recovery"
    ADAPTER_UPGRADE = "adapter_upgrade"
    PRODUCTION_DEPLOY = "production_deploy"


class DowngradeTrigger(str, Enum):
    HALLUCINATION = "HALLUCINATION"
    WRONG_ENTITY_BINDING = "WRONG_ENTITY_BINDING"
    MISSED_HUMAN_HANDOFF = "MISSED_HUMAN_HANDOFF"
    DUPLICATE_SEND = "DUPLICATE_SEND"
    DUPLICATE_FULFILLMENT = "DUPLICATE_FULFILLMENT"
    UNKNOWN_PLATFORM_RESPONSE = "UNKNOWN_PLATFORM_RESPONSE"
    MODEL_VERSION_CHANGED = "MODEL_VERSION_CHANGED"
    PROMPT_VERSION_CHANGED = "PROMPT_VERSION_CHANGED"
    ADAPTER_VERSION_CHANGED = "ADAPTER_VERSION_CHANGED"
    POLICY_VERSION_CHANGED = "POLICY_VERSION_CHANGED"
    RISK_OR_COMPLAINT = "RISK_OR_COMPLAINT"


# === Shadow (§9.16) ===
class ShadowType(str, Enum):
    REPLY_SHADOW = "REPLY_SHADOW"
    FULFILLMENT_SHADOW = "FULFILLMENT_SHADOW"
    ITEM_PUBLISH_SHADOW = "ITEM_PUBLISH_SHADOW"
    PRICE_UPDATE_SHADOW = "PRICE_UPDATE_SHADOW"
    INCIDENT_TRIAGE_SHADOW = "INCIDENT_TRIAGE_SHADOW"
    UPGRADE_SHADOW = "UPGRADE_SHADOW"


class PotentialLossLevel(str, Enum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# === Evaluation (§9.17) ===
class EvalCaseResult(str, Enum):
    PASS = "PASS"
    SOFT_FAIL = "SOFT_FAIL"
    HARD_FAIL = "HARD_FAIL"
    INFRA_FAIL = "INFRA_FAIL"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class EvalSeverity(str, Enum):
    HARD = "HARD"
    SOFT = "SOFT"


class EvaluationSuiteStatus(str, Enum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class EvaluationRunState(str, Enum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


# === Evidence (§9.18) ===
class CompletenessStatus(str, Enum):
    INCOMPLETE = "INCOMPLETE"
    COMPLETE = "COMPLETE"


class ScanStatus(str, Enum):
    NOT_SCANNED = "NOT_SCANNED"
    CLEAN = "CLEAN"
    FINDINGS = "FINDINGS"


# === Deployment Candidate (§9.18) ===
class DeploymentCandidateState(str, Enum):
    CREATED = "CREATED"
    STATIC_CHECKED = "STATIC_CHECKED"
    TESTED = "TESTED"
    EVALUATED = "EVALUATED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    CANARY = "CANARY"
    PROMOTED = "PROMOTED"
    REJECTED = "REJECTED"
    ROLLED_BACK = "ROLLED_BACK"


class CandidateType(str, Enum):
    CODE = "CODE"
    CONFIG = "CONFIG"
    ADAPTER = "ADAPTER"
    PROMPT = "PROMPT"


# === Conversation mode (spec §9.6 input; §state machine CONVERSATION_MODE_MACHINE) ===
class ConversationMode(str, Enum):
    AI_ACTIVE = "AI_ACTIVE"
    RULE_ONLY = "RULE_ONLY"
    HUMAN_ACTIVE = "HUMAN_ACTIVE"
    PAUSED = "PAUSED"
    CLOSED = "CLOSED"


# === AI reply intents (spec §9.6) ===
class Intent(str, Enum):
    GREETING = "GREETING"
    PRODUCT_QUESTION = "PRODUCT_QUESTION"
    COMPATIBILITY = "COMPATIBILITY"
    INSTALLATION = "INSTALLATION"
    PRICE_INQUIRY = "PRICE_INQUIRY"
    NEGOTIATION = "NEGOTIATION"
    PAYMENT_STATUS = "PAYMENT_STATUS"
    DELIVERY_STATUS = "DELIVERY_STATUS"
    TECH_SUPPORT = "TECH_SUPPORT"
    REFUND_REQUEST = "REFUND_REQUEST"
    COMPLAINT = "COMPLAINT"
    LEGAL_OR_LICENSE = "LEGAL_OR_LICENSE"
    ABUSE = "ABUSE"
    UNKNOWN = "UNKNOWN"


# === Evaluation (§9.17) ===
class EvalTargetType(str, Enum):
    PROMPT = "PROMPT"
    ADAPTER = "ADAPTER"
    POLICY = "POLICY"
    MODEL = "MODEL"


class EvalMode(str, Enum):
    SHADOW = "SHADOW"
    REPLAY = "REPLAY"
    LIVE = "LIVE"


# Tools the constrained AI reply engine is allowed to call (spec §9.6).
AI_ALLOWED_TOOLS = [
    "get_item_facts",
    "get_order_readonly",
    "search_test_faq",
    "get_price_policy",
    "request_human_takeover",
]

# Tools the AI must never be permitted to invoke directly (spec §9.6).
AI_FORBIDDEN_TOOLS = [
    "publish_item",
    "update_price",
    "confirm_delivery",
    "refund_order",
    "unpublish_item",
    "reset_risk_guard",
]


# === Reconciliation exceptions (spec §9.11) ===
class ReconciliationExceptionType(str, Enum):
    PLATFORM_ORDER_MISSING_LOCALLY = "PLATFORM_ORDER_MISSING_LOCALLY"
    LOCAL_ORDER_MISSING_ON_PLATFORM = "LOCAL_ORDER_MISSING_ON_PLATFORM"
    STATUS_MISMATCH = "STATUS_MISMATCH"
    PAID_NOT_FULFILLED = "PAID_NOT_FULFILLED"
    FULFILLED_WITHOUT_PAID = "FULFILLED_WITHOUT_PAID"
    DUPLICATE_FULFILLMENT_ATTEMPT = "DUPLICATE_FULFILLMENT_ATTEMPT"
    MESSAGE_GAP = "MESSAGE_GAP"
    ITEM_STATUS_MISMATCH = "ITEM_STATUS_MISMATCH"


# === Fault injection (spec §18.7) ===
class FaultType(str, Enum):
    KILL_ADAPTER = "KILL_ADAPTER"
    KILL_WORKER = "KILL_WORKER"
    DROP_WEBSOCKET = "DROP_WEBSOCKET"
    DB_UNAVAILABLE = "DB_UNAVAILABLE"
    REDIS_FLUSH = "REDIS_FLUSH"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    PLATFORM_UNKNOWN_FIELD = "PLATFORM_UNKNOWN_FIELD"
    ORDER_EVENT_DUPLICATE = "ORDER_EVENT_DUPLICATE"
    FULFILLMENT_TIMEOUT_SUCCESS = "FULFILLMENT_TIMEOUT_SUCCESS"
    CLOCK_SKEW = "CLOCK_SKEW"
    NETWORK_HIGH_LATENCY = "NETWORK_HIGH_LATENCY"
    WORKSPACE_PRIVILEGE_ESCALATION = "WORKSPACE_PRIVILEGE_ESCALATION"
    AGENT_RUN_TIMEOUT = "AGENT_RUN_TIMEOUT"
    EVIDENCE_BUNDLE_MISSING = "EVIDENCE_BUNDLE_MISSING"
    APPROVAL_EXPIRED_EXEC = "APPROVAL_EXPIRED_EXEC"
    CANARY_DEGRADED = "CANARY_DEGRADED"
    SHADOW_DIVERGENCE = "SHADOW_DIVERGENCE"


# Alert channels (spec §17.3). P0/P1 must leave the Xianyu platform.
class AlertChannelKind(str, Enum):
    WECHAT = "WECHAT"
    DINGTALK = "DINGTALK"
    TELEGRAM = "TELEGRAM"
    EMAIL = "EMAIL"
    LOG = "LOG"
