"""Reconciliation & compensation service (spec §9.11).

Compares local state against a platform snapshot (or a single platform order for
manual reconciliation) and records divergences. The highest-priority case,
``FULFILLED_WITHOUT_PAID``, raises a P0 incident and trips the global fulfillment
circuit breaker (spec §9.11).
"""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import CircuitScope, IncidentSeverity, ReconciliationExceptionType
from app.core.result import NotFoundError
from app.models.order import Order
from app.models.reconciliation import ReconciliationException
from app.services.alert_service import AlertService
from app.services.base import BaseService
from app.services.circuit_service import CircuitService
from app.services.incident_service import IncidentService
from app.services.order_service import _PLATFORM_ORDER_STATE_MAP as _PLAT_MAP


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# normalized views of an order state
_PAID = {
    "PAID", "PENDING_FULFILLMENT", "FULFILLING", "FULFILLED",
    "COMPLETED", "REFUND_REQUESTED", "REFUNDING", "REFUNDED",
}
_FULFILLED = {"FULFILLED", "COMPLETED", "REFUNDING", "REFUNDED"}


def _canon(state: Optional[str]) -> Optional[str]:
    """Map a raw platform state (WAIT_BUYER_PAY, SUCCESS, ...) to the XACP state."""
    if state is None:
        return None
    return _PLAT_MAP.get(state, state)


def _normalize(state: Optional[str]) -> tuple[bool, bool]:
    s = _canon(state)
    return (s in _PAID, s in _FULFILLED)


class ReconciliationService(BaseService):
    """Detect and record divergences between local and platform state."""

    async def reconcile_orders(
        self, account_id: str, platform_orders: list[dict[str, Any]]
    ) -> list[ReconciliationException]:
        """Compare every platform order for an account against local state."""
        local = await self._local_orders(account_id)
        by_pid = {o.platform_order_id: o for o in local if o.platform_order_id}

        seen_pids = set()
        exceptions: list[ReconciliationException] = []
        for po in platform_orders:
            pid = po.get("platform_order_id") or po.get("id")
            pstate = po.get("state")
            seen_pids.add(pid)
            local_order = by_pid.get(pid)
            if local_order is None:
                exceptions.append(await self._record(
                    account_id, ReconciliationExceptionType.PLATFORM_ORDER_MISSING_LOCALLY.value,
                    "ORDER", pid, local_state=None, platform_state=pstate,
                    detail="platform order has no local counterpart",
                ))
                continue
            exc = await self._classify(account_id, local_order.state, pstate, "ORDER", local_order.id, pid)
            if exc is not None:
                exceptions.append(exc)

        # local orders absent from the platform snapshot
        for o in local:
            if o.platform_order_id and o.platform_order_id not in seen_pids:
                exceptions.append(await self._record(
                    account_id, ReconciliationExceptionType.LOCAL_ORDER_MISSING_ON_PLATFORM.value,
                    "ORDER", o.id, local_state=o.state, platform_state=None,
                    detail="local order not present on platform snapshot",
                ))
        return exceptions

    async def reconcile_order(
        self, order_id: str, platform_state: Optional[str] = None
    ) -> Optional[ReconciliationException]:
        """Manual single-order reconciliation (spec §12.4 /orders/{id}/manual-reconcile).

        When ``platform_state`` is omitted the last synced ``order.platform_state``
        snapshot is used as the platform side of the comparison.
        """
        res = await self.db.execute(select(Order).where(Order.id == order_id))
        order = res.scalar_one_or_none()
        if order is None:
            raise NotFoundError("order", order_id)
        pstate = platform_state if platform_state is not None else order.platform_state
        return await self._classify(
            order.account_id, order.state, pstate, "ORDER", order.id, order.platform_order_id
        )

    async def list_exceptions(
        self, *, account_id: Optional[str] = None, resolved: Optional[bool] = None, limit: int = 100
    ) -> list[ReconciliationException]:
        conds = []
        if account_id:
            conds.append(ReconciliationException.account_id == account_id)
        if resolved is not None:
            conds.append(ReconciliationException.resolved == resolved)
        res = await self.db.execute(
            select(ReconciliationException)
            .where(*conds)
            .order_by(ReconciliationException.detected_at.desc())
            .limit(limit)
        )
        return list(res.scalars().all())

    async def resolve(self, exception_id: str, *, note: Optional[str] = None) -> ReconciliationException:
        """Mark a reconciliation exception as manually handled."""
        res = await self.db.execute(
            select(ReconciliationException).where(ReconciliationException.id == exception_id)
        )
        exc = res.scalar_one_or_none()
        if exc is None:
            raise NotFoundError("reconciliation exception", exception_id)
        exc.resolved = True
        exc.resolved_at = _utcnow()
        if note:
            exc.detail = f"{exc.detail or ''} | resolved: {note}".strip(" |")
        await self.db.flush()
        return exc

    # --- internals ---
    async def _classify(
        self,
        account_id: str,
        local_state: Optional[str],
        platform_state: Optional[str],
        entity_type: str,
        entity_id: str,
        platform_id: Optional[str],
    ) -> Optional[ReconciliationException]:
        local_paid, local_fulfilled = _normalize(local_state)
        plat_paid, plat_fulfilled = _normalize(platform_state)

        if local_fulfilled and not plat_paid:
            return await self._record(
                account_id, ReconciliationExceptionType.FULFILLED_WITHOUT_PAID.value,
                entity_type, entity_id, local_state, platform_state,
                detail="order fulfilled locally but platform shows not paid",
            )
        if local_paid and not plat_paid:
            return await self._record(
                account_id, ReconciliationExceptionType.PAID_NOT_FULFILLED.value,
                entity_type, entity_id, local_state, platform_state,
                detail="order paid locally but platform shows not paid",
            )
        if local_paid != plat_paid or local_fulfilled != plat_fulfilled:
            return await self._record(
                account_id, ReconciliationExceptionType.STATUS_MISMATCH.value,
                entity_type, entity_id, local_state, platform_state,
                detail="normalized paid/fulfilled flags diverge",
            )
        return None

    async def _record(
        self,
        account_id: str,
        exception_type: str,
        entity_type: str,
        entity_id: str,
        local_state: Optional[str],
        platform_state: Optional[str],
        detail: str,
    ) -> ReconciliationException:
        exc = ReconciliationException(
            id=gen_ulid(),
            account_id=account_id,
            exception_type=exception_type,
            entity_type=entity_type,
            entity_id=entity_id,
            local_state=local_state,
            platform_state=platform_state,
            detail=detail,
            resolved=False,
            detected_at=_utcnow(),
        )
        self.db.add(exc)
        await self.db.flush()
        # FULFILLED_WITHOUT_PAID is the highest-priority case (spec §9.11).
        if exception_type == ReconciliationExceptionType.FULFILLED_WITHOUT_PAID.value:
            await self._escalate(account_id, entity_id)
        return exc

    async def _escalate(self, account_id: str, order_id: str) -> None:
        await IncidentService(self.db).create(
            IncidentSeverity.P0.value,
            "FULFILLED_WITHOUT_PAID",
            f"Order {order_id} fulfilled locally without platform payment",
            account_id=account_id,
            order_id=order_id,
            details={"account_id": account_id, "order_id": order_id},
            created_by="reconciliation",
        )
        await CircuitService(self.db).open(
            CircuitScope.GLOBAL.value, capability="FULFILLMENT",
            reason="FULFILLED_WITHOUT_PAID detected during reconciliation",
            opened_by="reconciliation",
        )
        await AlertService(self.db).dispatch(
            IncidentSeverity.P0.value,
            "交付熔断：FULFILLED_WITHOUT_PAID",
            f"account={account_id} order={order_id} fulfilled without payment",
        )

    async def _local_orders(self, account_id: str) -> list[Order]:
        res = await self.db.execute(select(Order).where(Order.account_id == account_id))
        return list(res.scalars().all())
