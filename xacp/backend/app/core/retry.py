"""Retry classification for external writes (spec §15.2).

Decides whether a failed outbox action may be retried automatically, or must
be treated as final / require a platform-state verification first.
"""

from app.core.constants import AdapterErrorType

# Errors that MAY be retried automatically (§15.2 allow list):
#   - 网络超时        -> NETWORK_ERROR
#   - 临时 5xx        -> handled as NETWORK_ERROR by adapters
#   - Adapter 暂不可用 -> NETWORK_ERROR / ADAPTER_DOWN
#   - 明确可重试限流   -> RATE_LIMITED
_RETRYABLE = {
    AdapterErrorType.NETWORK_ERROR.value,
    AdapterErrorType.RATE_LIMITED.value,
}

# Errors that FORBID automatic retry (§15.2 deny list):
#   - 登录验证        -> AUTH_REQUIRED / TOKEN_EXPIRED
#   - 风控            -> RISK_CONTROL
#   - 参数错误        -> INVALID_ARGUMENT
#   - 平台拒绝        -> PLATFORM_REJECTED
#   - 未知写入结果     -> UNKNOWN (must query platform first)
_FORBIDDEN = {
    AdapterErrorType.AUTH_REQUIRED.value,
    AdapterErrorType.TOKEN_EXPIRED.value,
    AdapterErrorType.RISK_CONTROL.value,
    AdapterErrorType.INVALID_ARGUMENT.value,
    AdapterErrorType.PLATFORM_REJECTED.value,
    AdapterErrorType.UNKNOWN.value,
}


def is_retryable(error_type: str | None) -> bool:
    """Return True if the error type is on the automatic-retry allow list."""
    if error_type is None:
        return False
    return error_type in _RETRYABLE


def requires_verification(error_type: str | None) -> bool:
    """Unknown write result must be verified against the platform before retry.

    Per §15.2: 未知写入结果必须先查询平台状态，再决定是否重试。
    """
    return error_type == AdapterErrorType.UNKNOWN.value


def classify(error_type: str | None) -> str:
    """Classify a failure into RETRYABLE / FINAL / VERIFY.

    - RETRYABLE: safe to re-attempt automatically after backoff.
    - FINAL:     give up; no automatic retry (manual intervention required).
    - VERIFY:    response lost / unknown; query platform state before deciding.
    """
    if is_retryable(error_type):
        return "RETRYABLE"
    if requires_verification(error_type):
        return "VERIFY"
    return "FINAL"
