"""Risk class x autonomy level approval matrix (spec §9.14).

| Risk | L1     | L2   | L3          | L4              | L5                  |
|------|--------|------|-------------|-----------------|---------------------|
| R0   | auto   | auto | auto        | auto            | auto                |
| R1   | auto   | auto | auto        | auto            | auto                |
| R2   | forbid | draft| approval    | conditional     | conditional         |
| R3   | forbid | draft| approval    | strict allowlist| limited auto (gate) |
| R4   | forbid | draft| dual approval| forbidden      | forbidden           |
| R5   | forbid | draft| dual approval| forbidden      | forbidden           |

L0 means the capability is off entirely: everything is FORBIDDEN.

The Tool Gateway MUST re-evaluate this at execution time; it must never trust a
decision made during the agent's planning phase.
"""

from app.core.constants import AutonomyLevel, RiskClass, RiskDecision

_AUTO = RiskDecision.AUTO.value
_DRAFT = RiskDecision.DRAFT.value
_APPROVAL = RiskDecision.APPROVAL.value
_DUAL = RiskDecision.DUAL_APPROVAL.value
_COND = RiskDecision.CONDITIONAL_AUTO.value
_ALLOWLIST = RiskDecision.STRICT_ALLOWLIST.value
_LIMITED = RiskDecision.LIMITED_AUTO.value
_FORBID = RiskDecision.FORBIDDEN.value


APPROVAL_MATRIX: dict[str, dict[str, str]] = {
    "R0": {"L0": _FORBID, "L1": _AUTO, "L2": _AUTO, "L3": _AUTO, "L4": _AUTO, "L5": _AUTO},
    "R1": {"L0": _FORBID, "L1": _AUTO, "L2": _AUTO, "L3": _AUTO, "L4": _AUTO, "L5": _AUTO},
    "R2": {"L0": _FORBID, "L1": _FORBID, "L2": _DRAFT, "L3": _APPROVAL, "L4": _COND, "L5": _COND},
    "R3": {"L0": _FORBID, "L1": _FORBID, "L2": _DRAFT, "L3": _APPROVAL, "L4": _ALLOWLIST, "L5": _LIMITED},
    "R4": {"L0": _FORBID, "L1": _FORBID, "L2": _DRAFT, "L3": _DUAL, "L4": _FORBID, "L5": _FORBID},
    "R5": {"L0": _FORBID, "L1": _FORBID, "L2": _DRAFT, "L3": _DUAL, "L4": _FORBID, "L5": _FORBID},
}

# decisions that let the gateway execute right away (possibly with conditions)
EXECUTABLE_DECISIONS = {_AUTO, _COND, _ALLOWLIST, _LIMITED}
# decisions that require an ApprovalRequest before execution
APPROVAL_DECISIONS = {_APPROVAL, _DUAL}


def decide(risk_class: str, autonomy_level: str) -> str:
    """Return the RiskDecision for a (risk_class, autonomy_level) pair."""
    row = APPROVAL_MATRIX.get(risk_class)
    if row is None:
        raise ValueError(f"unknown risk class: {risk_class}")
    decision = row.get(autonomy_level)
    if decision is None:
        raise ValueError(f"unknown autonomy level: {autonomy_level}")
    return decision


def required_approvals(decision: str) -> int:
    """How many distinct approvers a decision needs (0 = no approval gate)."""
    if decision == _DUAL:
        return 2
    if decision == _APPROVAL:
        return 1
    return 0


def is_executable(decision: str) -> bool:
    return decision in EXECUTABLE_DECISIONS


def needs_approval(decision: str) -> bool:
    return decision in APPROVAL_DECISIONS


def is_forbidden(decision: str) -> bool:
    return decision == _FORBID


def is_draft_only(decision: str) -> bool:
    return decision == _DRAFT


ALL_RISK_CLASSES = [r.value for r in RiskClass]
ALL_AUTONOMY_LEVELS = [a.value for a in AutonomyLevel]
