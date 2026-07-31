"""Unified API result and error types."""

from typing import Any

from fastapi import status


class ApiError(Exception):
    """Application-level error that maps to an HTTP response."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any | None = None,
    ):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        super().__init__(message)


class NotFoundError(ApiError):
    def __init__(self, resource: str, resource_id: str | None = None):
        msg = f"{resource} not found"
        if resource_id:
            msg += f": {resource_id}"
        super().__init__(status.HTTP_404_NOT_FOUND, "NOT_FOUND", msg)


class ConflictError(ApiError):
    def __init__(self, message: str, details: Any | None = None):
        super().__init__(status.HTTP_409_CONFLICT, "CONFLICT", message, details)


class ValidationError(ApiError):
    def __init__(self, message: str, details: Any | None = None):
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "VALIDATION_ERROR", message, details)


class ForbiddenError(ApiError):
    def __init__(self, message: str = "Operation not permitted in current state", details: Any | None = None):
        super().__init__(status.HTTP_403_FORBIDDEN, "FORBIDDEN", message, details)


class CircuitOpenError(ApiError):
    def __init__(self, scope: str, capability: str | None = None):
        msg = f"Circuit open for {scope}"
        if capability:
            msg += f" / {capability}"
        super().__init__(status.HTTP_423_LOCKED, "CIRCUIT_OPEN", msg)


class RateLimitError(ApiError):
    def __init__(self, message: str = "Write rate limit exceeded", details: Any | None = None):
        super().__init__(status.HTTP_429_TOO_MANY_REQUESTS, "RATE_LIMITED", message, details)


class FaultInjectedError(ApiError):
    """Raised when an active fault-injection flag blocks an operation (spec §18.7)."""

    def __init__(self, fault_type: str, target: str | None = None):
        msg = f"Fault injected: {fault_type}"
        if target:
            msg += f" (target={target})"
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, "FAULT_INJECTED", msg,
                         {"fault_type": fault_type, "target": target})


class ApiResult:
    """Consistent response envelope."""

    @staticmethod
    def ok(data: Any = None, meta: Any = None) -> dict:
        return {"success": True, "data": data, "meta": meta or {}}

    @staticmethod
    def error(code: str, message: str, details: Any = None) -> dict:
        return {"success": False, "error": {"code": code, "message": message, "details": details}}
