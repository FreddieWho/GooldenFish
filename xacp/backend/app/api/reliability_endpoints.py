"""API routers for the Reliability Plane (spec §9.11, §17.3, §18.7).

Mounted under ``/api/v1`` alongside the core and agent routers.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.reliability import AlertDispatch, FaultInject, ReconcileRequest
from app.services.alert_service import AlertService
from app.services.fault_service import FaultService
from app.services.reconciliation_service import ReconciliationService

RELIABILITY_ROUTERS: list[APIRouter] = []


def _ok(data, meta=None):
    return {"success": True, "data": data, "meta": meta or {}}


# --------------------------------------------------------------------------- #
# Reconciliation (§9.11)
# --------------------------------------------------------------------------- #
rc = APIRouter(tags=["reconciliation"])


@rc.post("/reconciliation/run")
async def run_reconciliation(body: ReconcileRequest, db: AsyncSession = Depends(get_db)):
    """Compare a platform order snapshot against local state for one account."""
    svc = ReconciliationService(db)
    rows = await svc.reconcile_orders(
        body.account_id, [o.model_dump() for o in body.platform_orders]
    )
    return _ok([r.to_dict() for r in rows], {"exception_count": len(rows)})


@rc.get("/reconciliation/exceptions")
async def list_reconciliation_exceptions(
    account_id: str | None = None,
    resolved: bool | None = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    rows = await ReconciliationService(db).list_exceptions(
        account_id=account_id, resolved=resolved, limit=limit
    )
    return _ok([r.to_dict() for r in rows])


@rc.post("/reconciliation/exceptions/{exception_id}/resolve")
async def resolve_reconciliation_exception(
    exception_id: str, note: str | None = None, db: AsyncSession = Depends(get_db)
):
    exc = await ReconciliationService(db).resolve(exception_id, note=note)
    return _ok(exc.to_dict())


RELIABILITY_ROUTERS.append(rc)


# --------------------------------------------------------------------------- #
# Alerts (§17.3)
# --------------------------------------------------------------------------- #
al = APIRouter(prefix="/alerts", tags=["alerts"])


@al.get("")
async def list_alerts(
    severity: str | None = None,
    status: str | None = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    rows = await AlertService(db).list(severity=severity, status=status, limit=limit)
    return _ok([r.to_dict() for r in rows])


@al.post("/test")
async def dispatch_test_alert(body: AlertDispatch, db: AsyncSession = Depends(get_db)):
    """Send a test alert; P0/P1 are forced onto an off-platform channel."""
    rows = await AlertService(db).dispatch(
        body.severity, body.title, body.body, channels=body.channels, target=body.target
    )
    return _ok([r.to_dict() for r in rows])


RELIABILITY_ROUTERS.append(al)


# --------------------------------------------------------------------------- #
# Fault injection (§18.7)
# --------------------------------------------------------------------------- #
fi = APIRouter(prefix="/faults", tags=["faults"])


@fi.get("")
async def list_faults(
    active_only: bool = True,
    fault_type: str | None = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
):
    rows = await FaultService(db).list(
        active_only=active_only, fault_type=fault_type, limit=limit
    )
    return _ok([r.to_dict() for r in rows])


@fi.post("")
async def inject_fault(body: FaultInject, db: AsyncSession = Depends(get_db)):
    fault = await FaultService(db).inject(
        body.fault_type,
        target=body.target,
        scope=body.scope,
        account_id=body.account_id,
        config=body.config,
        ttl_seconds=body.ttl_seconds,
    )
    return _ok(fault.to_dict())


@fi.post("/{fault_id}/revoke")
async def revoke_fault(fault_id: str, db: AsyncSession = Depends(get_db)):
    fault = await FaultService(db).revoke(fault_id)
    return _ok(fault.to_dict())


@fi.post("/expire-due")
async def expire_due_faults(db: AsyncSession = Depends(get_db)):
    n = await FaultService(db).expire_due()
    return _ok({"expired": n})


RELIABILITY_ROUTERS.append(fi)
