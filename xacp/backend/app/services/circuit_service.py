"""Circuit breaker service (spec §9.10)."""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import CircuitScope, CircuitState
from app.core.state_machine import CIRCUIT_STATE_MACHINE, InvalidTransitionError
from app.models.circuit import CircuitBreaker
from app.services.base import BaseService


class CircuitService(BaseService):
    """Manage circuit breakers for GLOBAL / ACCOUNT / CAPABILITY scopes."""

    async def get_or_create(
        self, scope_type: str, scope_id: Optional[str] = None, capability: Optional[str] = None
    ) -> CircuitBreaker:
        stmt = select(CircuitBreaker).where(
            CircuitBreaker.scope_type == scope_type,
            CircuitBreaker.scope_id == scope_id,
            CircuitBreaker.capability == capability,
        )
        res = await self.db.execute(stmt)
        cb = res.scalar_one_or_none()
        if cb is None:
            cb = CircuitBreaker(
                id=gen_ulid(),
                scope_type=scope_type,
                scope_id=scope_id,
                capability=capability,
                state=CircuitState.CLOSED.value,
            )
            self.db.add(cb)
            await self.db.flush()
        return cb

    async def get_state(
        self, scope_type: str, scope_id: Optional[str] = None, capability: Optional[str] = None
    ) -> str:
        cb = await self.get_or_create(scope_type, scope_id, capability)
        return cb.state

    async def is_open(
        self, scope_type: str, scope_id: Optional[str] = None, capability: Optional[str] = None
    ) -> bool:
        """A circuit blocks when OPEN or MANUAL_HOLD."""
        state = await self.get_state(scope_type, scope_id, capability)
        return state in (CircuitState.OPEN.value, CircuitState.MANUAL_HOLD.value)

    async def open(
        self,
        scope_type: str,
        scope_id: Optional[str] = None,
        capability: Optional[str] = None,
        reason: Optional[str] = None,
        opened_by: Optional[str] = None,
        evidence: Optional[dict] = None,
    ) -> CircuitBreaker:
        cb = await self.get_or_create(scope_type, scope_id, capability)
        CIRCUIT_STATE_MACHINE.validate(cb.state, CircuitState.OPEN.value)
        cb.state = CircuitState.OPEN.value
        cb.reason = reason
        cb.opened_at = datetime.now(timezone.utc)
        cb.opened_by = opened_by
        cb.evidence_jsonb = evidence
        await self.db.flush()
        return cb

    async def half_open(
        self,
        scope_type: str,
        scope_id: Optional[str] = None,
        capability: Optional[str] = None,
    ) -> CircuitBreaker:
        cb = await self.get_or_create(scope_type, scope_id, capability)
        CIRCUIT_STATE_MACHINE.validate(cb.state, CircuitState.HALF_OPEN.value)
        cb.state = CircuitState.HALF_OPEN.value
        cb.half_open_at = datetime.now(timezone.utc)
        await self.db.flush()
        return cb

    async def close(
        self,
        scope_type: str,
        scope_id: Optional[str] = None,
        capability: Optional[str] = None,
        closed_by: Optional[str] = None,
    ) -> CircuitBreaker:
        cb = await self.get_or_create(scope_type, scope_id, capability)
        CIRCUIT_STATE_MACHINE.validate(cb.state, CircuitState.CLOSED.value)
        cb.state = CircuitState.CLOSED.value
        cb.closed_at = datetime.now(timezone.utc)
        cb.closed_by = closed_by
        await self.db.flush()
        return cb
