"""API dependencies: DB session, idempotency key, current actor."""

from typing import Optional

from fastapi import Header, Request

from app.db import get_db  # re-exported for routers


def get_idempotency_key(
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> Optional[str]:
    """Extract the client-supplied idempotency key for write endpoints (spec §12.2)."""
    return idempotency_key


def get_request_id(request: Request) -> str:
    """Return a stable request id for audit correlation (X-Request-ID or generated)."""
    return request.headers.get("X-Request-ID") or getattr(request.state, "request_id", "unknown")


def get_actor(request: Request) -> str:
    """Resolved actor id (user scope). Placeholder for auth integration (§12)."""
    return request.headers.get("X-Actor-Id") or "api"
