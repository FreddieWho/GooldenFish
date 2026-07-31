"""Generic finite state machine helper for status/state transitions.

Used by account status, event status, item status, conversation mode,
order state, fulfillment state, circuit breaker state (spec §9.x).
"""

from typing import Dict, Iterable, Set


class InvalidTransitionError(Exception):
    """Raised when a disallowed state transition is attempted."""

    def __init__(self, frm: str, to: str, allowed: Set[str] | None = None):
        self.frm = frm
        self.to = to
        self.allowed = allowed
        msg = f"Invalid transition: {frm} -> {to}"
        if allowed is not None:
            msg += f" (allowed: {sorted(allowed)})"
        super().__init__(msg)


class StateMachine:
    """Declarative state machine: allowed[from_state] = {to_state, ...}."""

    def __init__(self, allowed: Dict[str, Iterable[str]]):
        self.allowed: Dict[str, Set[str]] = {k: set(v) for k, v in allowed.items()}

    def can_transition(self, frm: str, to: str) -> bool:
        return to in self.allowed.get(frm, set())

    def validate(self, frm: str, to: str) -> None:
        if not self.can_transition(frm, to):
            raise InvalidTransitionError(frm, to, self.allowed.get(frm))

    def transitions_from(self, frm: str) -> Set[str]:
        return set(self.allowed.get(frm, set()))


# --- Pre-defined machines from the spec ---

ACCOUNT_STATE_MACHINE = StateMachine(
    {
        "DISABLED": {"STARTING", "PAUSED"},
        "STARTING": {"HEALTHY", "DEGRADED", "ERROR", "AUTH_REQUIRED", "RISK_BLOCKED"},
        "HEALTHY": {"DEGRADED", "READ_ONLY", "AUTH_REQUIRED", "RISK_BLOCKED", "PAUSED", "ERROR", "DISABLED"},
        "DEGRADED": {"HEALTHY", "READ_ONLY", "AUTH_REQUIRED", "RISK_BLOCKED", "PAUSED", "ERROR"},
        "READ_ONLY": {"HEALTHY", "AUTH_REQUIRED", "RISK_BLOCKED", "PAUSED", "ERROR"},
        "AUTH_REQUIRED": {"HEALTHY", "DEGRADED", "RISK_BLOCKED", "ERROR", "DISABLED"},
        "RISK_BLOCKED": {"AUTH_REQUIRED", "HEALTHY", "ERROR", "DISABLED"},
        "PAUSED": {"STARTING", "HEALTHY", "DISABLED"},
        "ERROR": {"STARTING", "DISABLED", "PAUSED"},
    }
)

ORDER_STATE_MACHINE = StateMachine(
    {
        "DISCOVERED": {"PENDING_PAYMENT", "CANCELLED", "UNKNOWN"},
        "PENDING_PAYMENT": {"PAID", "CANCELLED", "UNKNOWN"},
        "PAID": {"PENDING_FULFILLMENT", "REFUND_REQUESTED", "CANCELLED", "UNKNOWN"},
        "PENDING_FULFILLMENT": {"FULFILLING", "REFUND_REQUESTED", "UNKNOWN"},
        "FULFILLING": {"FULFILLED", "FAILED_RETRYABLE", "REFUND_REQUESTED", "UNKNOWN"},
        "FULFILLED": {"COMPLETED", "REFUND_REQUESTED", "UNKNOWN"},
        "COMPLETED": {"REFUND_REQUESTED"},
        "REFUND_REQUESTED": {"REFUNDING", "REFUNDED", "PAID"},
        "REFUNDING": {"REFUNDED", "REFUND_REQUESTED"},
        "REFUNDED": set(),
        "CANCELLED": set(),
        "UNKNOWN": {"DISCOVERED", "PENDING_PAYMENT", "PAID", "CANCELLED"},
    }
)

CIRCUIT_STATE_MACHINE = StateMachine(
    {
        "CLOSED": {"OPEN", "MANUAL_HOLD"},
        # OPEN allows direct CLOSED (manual force-recovery by owner) in addition to probe flow
        "OPEN": {"HALF_OPEN", "MANUAL_HOLD", "CLOSED"},
        "HALF_OPEN": {"CLOSED", "OPEN", "MANUAL_HOLD"},
        "MANUAL_HOLD": {"CLOSED", "OPEN"},
    }
)

EVENT_STATE_MACHINE = StateMachine(
    {
        # event-first: received from adapter -> durably persisted
        "RECEIVED": {"PERSISTED", "IGNORED"},
        "PERSISTED": {"PARSED", "IGNORED", "FAILED"},
        # parsed/bind to conversation/item/order -> dispatched to handlers -> processed
        "PARSED": {"DISPATCHED", "IGNORED", "FAILED"},
        "DISPATCHED": {"PROCESSED", "FAILED"},
        # failed events may be retried (re-enter pipeline) or dead-lettered after max retries
        "FAILED": {"PERSISTED", "DEAD_LETTER"},
        "IGNORED": set(),
        "PROCESSED": set(),
        "DEAD_LETTER": set(),
    }
)

ITEM_STATE_MACHINE = StateMachine(
    {
        # draft -> validate (risk scan) -> ready -> publish -> published
        "DRAFT": {"VALIDATING", "READY", "PUBLISHING", "RISK_BLOCKED", "UNPUBLISHED"},
        "VALIDATING": {"READY", "RISK_BLOCKED", "FAILED"},
        "READY": {"PUBLISHING", "RISK_BLOCKED", "FAILED", "UNPUBLISHED"},
        "PUBLISHING": {"PUBLISHED", "FAILED"},
        "PUBLISHED": {"UPDATING", "UNPUBLISHING", "UNPUBLISHED", "FAILED"},
        "UPDATING": {"PUBLISHED", "FAILED"},
        "UNPUBLISHING": {"UNPUBLISHED", "FAILED"},
        "UNPUBLISHED": {"PUBLISHING", "READY", "VALIDATING", "FAILED"},
        # recover from terminal-ish states
        "FAILED": {"DRAFT", "VALIDATING", "PUBLISHING", "UPDATING", "UNPUBLISHING"},
        "RISK_BLOCKED": {"DRAFT", "VALIDATING"},
    }
)

CONVERSATION_MODE_MACHINE = StateMachine(
    {
        # AI_ACTIVE: AI auto-replies; RULE_ONLY: scripted only; HUMAN_ACTIVE: human owns thread
        "AI_ACTIVE": {"RULE_ONLY", "HUMAN_ACTIVE", "PAUSED", "CLOSED"},
        "RULE_ONLY": {"AI_ACTIVE", "HUMAN_ACTIVE", "PAUSED", "CLOSED"},
        "HUMAN_ACTIVE": {"AI_ACTIVE", "PAUSED", "CLOSED"},
        "PAUSED": {"AI_ACTIVE", "RULE_ONLY", "HUMAN_ACTIVE", "CLOSED"},
        "CLOSED": {"AI_ACTIVE", "RULE_ONLY"},
    }
)

FULFILLMENT_STATE_MACHINE = StateMachine(
    {
        # spec §9.8 test fulfillment lifecycle
        "NOT_ELIGIBLE": {"ELIGIBLE", "BLOCKED"},
        "ELIGIBLE": {"RESERVED", "BLOCKED"},
        "RESERVED": {"SENDING", "BLOCKED", "FAILED_RETRYABLE"},
        "SENDING": {"SENT", "FAILED_RETRYABLE", "FAILED_FINAL", "BLOCKED"},
        "SENT": {"CONFIRMED", "FAILED_RETRYABLE"},
        "CONFIRMED": set(),  # terminal: success
        # retryable failures may re-enter the send flow or be finalized/blocked
        "FAILED_RETRYABLE": {"RESERVED", "SENDING", "FAILED_FINAL", "BLOCKED"},
        "FAILED_FINAL": set(),  # terminal: dead
        "BLOCKED": {"ELIGIBLE", "RESERVED"},  # manual unblock re-enters flow
    }
)


OUTBOX_STATE_MACHINE = StateMachine(
    {
        # spec §15.1 reliable external-write outbox
        "PENDING": {"CLAIMED", "FAILED_FINAL", "BLOCKED_BY_CIRCUIT"},
        "CLAIMED": {"EXECUTING", "FAILED_RETRYABLE", "FAILED_FINAL"},
        "EXECUTING": {"SUCCEEDED", "FAILED_RETRYABLE", "FAILED_FINAL", "BLOCKED_BY_CIRCUIT"},
        "SUCCEEDED": set(),  # terminal: written to platform
        "FAILED_RETRYABLE": {"CLAIMED", "FAILED_FINAL"},  # re-claim after backoff
        "FAILED_FINAL": set(),  # terminal: give up (manual re-enqueue only)
        "BLOCKED_BY_CIRCUIT": {"PENDING", "FAILED_FINAL"},  # re-enter when circuit closes
    }
)


INCIDENT_STATUS_MACHINE = StateMachine(
    {
        # spec §10.9 exception-center lifecycle
        "OPEN": {"ACKNOWLEDGED", "ASSIGNED", "RESOLVED", "CLOSED"},
        "ACKNOWLEDGED": {"ASSIGNED", "RESOLVED", "CLOSED"},
        "ASSIGNED": {"RESOLVED", "CLOSED"},
        "RESOLVED": {"CLOSED", "REOPENED"},
        "CLOSED": {"REOPENED"},
        "REOPENED": {"ACKNOWLEDGED", "ASSIGNED", "RESOLVED", "CLOSED"},
    }
)


# --- Agent Operations Plane (spec §9.13 - §9.18) ---

# Any non-terminal Agent Run can be quarantined / cancelled / timed out.
_AGENT_ABORTS = {"CANCELLED", "TIMED_OUT", "QUARANTINED", "FAILED"}

AGENT_RUN_STATE_MACHINE = StateMachine(
    {
        # spec §9.13: SUCCEEDED can only be written by the deterministic validator.
        # The agent itself may only reach VALIDATING (VALIDATION_REQUESTED).
        "CREATED": {"PLANNING"} | _AGENT_ABORTS,
        "PLANNING": {"AWAITING_APPROVAL", "PROVISIONING"} | _AGENT_ABORTS,
        "AWAITING_APPROVAL": {"PROVISIONING", "PLANNING"} | _AGENT_ABORTS,
        "PROVISIONING": {"RUNNING"} | _AGENT_ABORTS,
        "RUNNING": {"PAUSED", "VALIDATING", "AWAITING_APPROVAL"} | _AGENT_ABORTS,
        "PAUSED": {"RUNNING"} | _AGENT_ABORTS,
        # only the deterministic validator may move VALIDATING -> SUCCEEDED
        "VALIDATING": {"SUCCEEDED", "RUNNING"} | _AGENT_ABORTS,
        "SUCCEEDED": set(),
        "FAILED": set(),
        "CANCELLED": set(),
        "TIMED_OUT": set(),
        "QUARANTINED": set(),
    }
)

AGENT_STEP_STATE_MACHINE = StateMachine(
    {
        "PENDING": {"RUNNING", "SKIPPED"},
        "RUNNING": {"SUCCEEDED", "FAILED"},
        "SUCCEEDED": set(),
        "FAILED": set(),
        "SKIPPED": set(),
    }
)

TOOL_INVOCATION_STATE_MACHINE = StateMachine(
    {
        "REQUESTED": {"AWAITING_APPROVAL", "APPROVED", "DENIED"},
        "AWAITING_APPROVAL": {"APPROVED", "DENIED"},
        "APPROVED": {"EXECUTING", "DENIED"},
        "EXECUTING": {"SUCCEEDED", "FAILED"},
        "DENIED": set(),
        "SUCCEEDED": set(),
        "FAILED": set(),
    }
)

APPROVAL_STATUS_MACHINE = StateMachine(
    {
        "PENDING": {"APPROVED", "REJECTED", "EXPIRED", "REVOKED"},
        # an approval already granted can still be revoked or expire
        "APPROVED": {"REVOKED", "EXPIRED"},
        "REJECTED": set(),
        "EXPIRED": set(),
        "REVOKED": set(),
    }
)

EVALUATION_RUN_STATE_MACHINE = StateMachine(
    {
        "CREATED": {"RUNNING", "FAILED"},
        "RUNNING": {"COMPLETED", "FAILED"},
        "COMPLETED": set(),
        "FAILED": set(),
    }
)

EVALUATION_SUITE_STATUS_MACHINE = StateMachine(
    {
        "DRAFT": {"PUBLISHED", "ARCHIVED"},
        "PUBLISHED": {"ARCHIVED"},
        "ARCHIVED": set(),
    }
)

DEPLOYMENT_CANDIDATE_STATE_MACHINE = StateMachine(
    {
        # spec §9.18: candidate must pass static -> test -> eval -> approval -> canary
        "CREATED": {"STATIC_CHECKED", "REJECTED"},
        "STATIC_CHECKED": {"TESTED", "REJECTED"},
        "TESTED": {"EVALUATED", "REJECTED"},
        "EVALUATED": {"AWAITING_APPROVAL", "REJECTED"},
        "AWAITING_APPROVAL": {"CANARY", "REJECTED"},
        "CANARY": {"PROMOTED", "ROLLED_BACK", "REJECTED"},
        "PROMOTED": {"ROLLED_BACK"},
        "REJECTED": set(),
        "ROLLED_BACK": set(),
    }
)
