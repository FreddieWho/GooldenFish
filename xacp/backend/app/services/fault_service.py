"""Fault injection service (spec §18.7).

Operators and the test harness can activate fault flags (kill adapter, DB
outage, LLM timeout, agent timeout, ...). Active faults are queried by a gate
before sensitive operations so the system behaves as if the fault were real.
Faults auto-expire via ``expires_at``.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import FaultType
from app.core.result import FaultInjectedError
from app.models.fault import FaultInjection
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FaultService(BaseService):
    """Store, query and expire fault-injection flags."""

    async def inject(
        self,
        fault_type: str,
        *,
        target: Optional[str] = None,
        scope: str = "GLOBAL",
        account_id: Optional[str] = None,
        config: Optional[dict[str, Any]] = None,
        ttl_seconds: int = 600,
        created_by: Optional[str] = None,
    ) -> FaultInjection:
        fault = FaultInjection(
            id=gen_ulid(),
            fault_type=fault_type,
            target=target,
            scope=scope,
            account_id=account_id,
            active=True,
            config_jsonb=config or {},
            created_by=created_by,
            created_at=_utcnow(),
            expires_at=_utcnow() + timedelta(seconds=ttl_seconds),
        )
        self.db.add(fault)
        await self.db.flush()
        return fault

    async def revoke(self, fault_id: str) -> FaultInjection:
        fault = await self._require(fault_id)
        fault.active = False
        fault.revoked_at = _utcnow()
        await self.db.flush()
        return fault

    async def list(
        self, *, active_only: bool = True, fault_type: Optional[str] = None, limit: int = 100
    ) -> list[FaultInjection]:
        conds = []
        if active_only:
            conds.append(FaultInjection.active == True)  # noqa: E712
        if fault_type:
            conds.append(FaultInjection.fault_type == fault_type)
        res = await self.db.execute(
            select(FaultInjection).where(*conds).order_by(FaultInjection.created_at.desc()).limit(limit)
        )
        return list(res.scalars().all())

    async def is_active(
        self,
        fault_type: str,
        *,
        target: Optional[str] = None,
        account_id: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> bool:
        now = now or _utcnow()
        res = await self.db.execute(
            select(FaultInjection).where(
                FaultInjection.fault_type == fault_type,
                FaultInjection.active == True,  # noqa: E712
            )
        )
        for f in res.scalars().all():
            if self._expired(f, now):
                continue
            if f.scope == "ACCOUNT" and account_id and f.account_id != account_id:
                continue
            if f.target is not None and target is not None and f.target != target:
                continue
            return True
        return False

    async def assert_not_active(
        self, fault_type: str, *, target: Optional[str] = None, account_id: Optional[str] = None
    ) -> None:
        """Raise FaultInjectedError if the fault is currently active."""
        if await self.is_active(fault_type, target=target, account_id=account_id):
            raise FaultInjectedError(fault_type, target)

    async def expire_due(self, now: Optional[datetime] = None) -> int:
        now = now or _utcnow()
        count = 0
        for f in await self.list(active_only=True):
            if self._expired(f, now):
                f.active = False
                f.revoked_at = now
                count += 1
        await self.db.flush()
        return count

    # --- internal ---
    @staticmethod
    def _expired(f: FaultInjection, now: datetime) -> bool:
        if f.expires_at is None:
            return False
        exp = f.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return exp <= now

    async def _require(self, fault_id: str) -> FaultInjection:
        res = await self.db.execute(select(FaultInjection).where(FaultInjection.id == fault_id))
        fault = res.scalar_one_or_none()
        if fault is None:
            from app.core.result import NotFoundError
            raise NotFoundError("fault injection", fault_id)
        return fault
