"""API routers for the core XACP domains (spec §12.1–12.8).

Assembled into a single ``api_router`` under the ``/api/v1`` prefix.
Service-level errors (ApiError subclasses) are converted to the ApiResult
envelope by the exception handler wired in ``app.main``.
"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_idempotency_key
from app.core.constants import CircuitScope
from app.models.account import XianyuAccount
from app.models.audit import AuditLog
from app.models.incident import Incident
from app.models.item import ItemOperation
from app.models.order import Order, OrderStateHistory
from app.adapters.registry import AdapterRegistry
from app.schemas.account import AccountCreate, AccountUpdate, CircuitControl, CookieImport
from app.schemas.conversation import ConversationCreate, MessageSend
from app.schemas.item import ItemCreate, ItemUpdate, ItemPublish
from app.schemas.policy import PolicyCreate
from app.services import (
    AccountService,
    CircuitService,
    ConversationService,
    EventService,
    FulfillmentService,
    IncidentService,
    ItemService,
    MessageService,
    OrderService,
    PolicyService,
    ReconciliationService,
)


# Sub-routers are exported as a flat list so the app can mount each directly
# (avoids nested _IncludedRouter wrapping that skips route flattening).
ROUTERS = []


# --------------------------------------------------------------------------- #
# Accounts (§12.1)
# --------------------------------------------------------------------------- #
accounts = APIRouter(prefix="/accounts", tags=["accounts"])


@accounts.get("")
async def list_accounts(status: str | None = None, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    items = await svc.list(status=status)
    return {"success": True, "data": [a.to_dict() for a in items], "meta": {}}


@accounts.post("")
async def create_account(
    body: AccountCreate, db: AsyncSession = Depends(get_db), idem: str | None = Depends(get_idempotency_key)
):
    svc = AccountService(db)
    a = await svc.create(body, actor_id="api")
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.get("/{account_id}")
async def get_account(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.get(account_id)
    if a is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"account {account_id} not found"}}
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.patch("/{account_id}")
async def update_account(account_id: str, body: AccountUpdate, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.update(account_id, body, actor_id="api")
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.post("/{account_id}/start")
async def start_account(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.start(account_id, actor_id="api")
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.post("/{account_id}/pause")
async def pause_account(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.pause(account_id, actor_id="api")
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.post("/{account_id}/read-only")
async def read_only_account(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.change_status(account_id, "READ_ONLY", actor_id="api")
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.post("/{account_id}/auth/import-cookie")
async def import_cookie(account_id: str, body: CookieImport, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.import_cookie(account_id, body, actor_id="api")
    return {"success": True, "data": a.to_dict(), "meta": {}}


@accounts.get("/{account_id}/health")
async def account_health(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    a = await svc.get(account_id)
    if a is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"account {account_id} not found"}}
    return {
        "success": True,
        "data": {"account_id": account_id, "status": a.status, "write_enabled": a.write_enabled},
        "meta": {},
    }


@accounts.post("/{account_id}/circuit/open")
async def circuit_open(account_id: str, body: CircuitControl | None = None, db: AsyncSession = Depends(get_db)):
    svc = AccountService(db)
    await svc.open_circuit(account_id, reason=body.reason if body else None, actor_id="api")
    return {"success": True, "data": {"account_id": account_id, "state": "OPEN"}, "meta": {}}


@accounts.post("/{account_id}/circuit/half-open")
async def circuit_half_open(account_id: str, db: AsyncSession = Depends(get_db)):
    await CircuitService(db).half_open(CircuitScope.ACCOUNT.value, scope_id=account_id)
    return {"success": True, "data": {"account_id": account_id, "state": "HALF_OPEN"}, "meta": {}}


@accounts.post("/{account_id}/circuit/close")
async def circuit_close(account_id: str, db: AsyncSession = Depends(get_db)):
    await CircuitService(db).close(CircuitScope.ACCOUNT.value, scope_id=account_id, closed_by="api")
    return {"success": True, "data": {"account_id": account_id, "state": "CLOSED"}, "meta": {}}


ROUTERS.append(accounts)


# --------------------------------------------------------------------------- #
# Items (§12.2)
# --------------------------------------------------------------------------- #
items = APIRouter(prefix="/items", tags=["items"])


@items.get("")
async def list_items(account_id: str, include_test: bool = True, db: AsyncSession = Depends(get_db)):
    svc = ItemService(db)
    rows = await svc.list_for_account(account_id, include_test=include_test)
    return {"success": True, "data": [i.to_dict() for i in rows], "meta": {}}


@items.post("/drafts")
async def create_draft(
    account_id: str,
    body: ItemCreate,
    db: AsyncSession = Depends(get_db),
    idem: str | None = Depends(get_idempotency_key),
):
    svc = ItemService(db)
    item = await svc.create_draft(account_id, body)
    return {"success": True, "data": item.to_dict(), "meta": {}}


@items.get("/{item_id}")
async def get_item(item_id: str, db: AsyncSession = Depends(get_db)):
    svc = ItemService(db)
    item = await svc.get(item_id)
    if item is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"item {item_id} not found"}}
    return {"success": True, "data": item.to_dict(), "meta": {}}


@items.patch("/{item_id}")
async def update_item(item_id: str, body: ItemUpdate, db: AsyncSession = Depends(get_db)):
    svc = ItemService(db)
    item = await svc.update(item_id, body)
    return {"success": True, "data": item.to_dict(), "meta": {}}


@items.post("/{item_id}/validate")
async def validate_item(item_id: str, db: AsyncSession = Depends(get_db)):
    svc = ItemService(db)
    result = await svc.risk_scan(item_id)
    return {"success": True, "data": result, "meta": {}}


@items.post("/{item_id}/dry-run")
async def dry_run_item(item_id: str, db: AsyncSession = Depends(get_db)):
    svc = ItemService(db)
    result = await svc.publish(item_id, dry_run=True, automated=True)
    # dry-run returns a dict result (item + risk scan), not the ORM model
    return {"success": True, "data": result, "meta": {}}


@items.post("/{item_id}/publish")
async def publish_item(
    item_id: str,
    body: ItemPublish | None = None,
    db: AsyncSession = Depends(get_db),
    idem: str | None = Depends(get_idempotency_key),
):
    svc = ItemService(db)
    approved = body.approved if body else False
    item = await svc.publish(item_id, approved=approved, idem_key=idem)
    return {"success": True, "data": item.to_dict(), "meta": {}}


@items.post("/{item_id}/sync")
async def sync_item(item_id: str, db: AsyncSession = Depends(get_db)):
    svc = ItemService(db)
    item = await svc.sync_status(item_id)
    return {"success": True, "data": item.to_dict(), "meta": {}}


@items.post("/{item_id}/unpublish")
async def unpublish_item(item_id: str, db: AsyncSession = Depends(get_db), idem: str | None = Depends(get_idempotency_key)):
    svc = ItemService(db)
    item = await svc.unpublish(item_id, idem_key=idem)
    return {"success": True, "data": item.to_dict(), "meta": {}}


@items.get("/{item_id}/operations")
async def item_operations(item_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(ItemOperation).where(ItemOperation.item_id == item_id).order_by(ItemOperation.created_at.desc())
    res = await db.execute(stmt)
    rows = res.scalars().all()
    return {"success": True, "data": [o.to_dict() for o in rows], "meta": {}}


ROUTERS.append(items)


# --------------------------------------------------------------------------- #
# Conversations & Messages (§12.3)
# --------------------------------------------------------------------------- #
conv = APIRouter(prefix="/conversations", tags=["conversations"])


@conv.get("")
async def list_conversations(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = ConversationService(db)
    rows = await svc.list_for_account(account_id)
    return {"success": True, "data": [c.to_dict() for c in rows], "meta": {}}


@conv.post("")
async def create_conversation(account_id: str, body: ConversationCreate, db: AsyncSession = Depends(get_db)):
    svc = ConversationService(db)
    c = await svc.create(account_id, body)
    return {"success": True, "data": c.to_dict(), "meta": {}}


@conv.get("/{conversation_id}")
async def get_conversation(conversation_id: str, db: AsyncSession = Depends(get_db)):
    svc = ConversationService(db)
    c = await svc.get(conversation_id)
    if c is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"conversation {conversation_id} not found"}}
    return {"success": True, "data": c.to_dict(), "meta": {}}


@conv.get("/{conversation_id}/messages")
async def list_messages(conversation_id: str, limit: int = 50, db: AsyncSession = Depends(get_db)):
    svc = MessageService(db)
    rows = await svc.list_for_conversation(conversation_id, limit=limit)
    return {"success": True, "data": [m.to_dict() for m in rows], "meta": {}}


@conv.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    body: MessageSend,
    db: AsyncSession = Depends(get_db),
    idem: str | None = Depends(get_idempotency_key),
):
    svc = MessageService(db)
    m = await svc.send(conversation_id, body)
    return {"success": True, "data": m.to_dict(), "meta": {}}


@conv.post("/{conversation_id}/takeover")
async def takeover(conversation_id: str, db: AsyncSession = Depends(get_db)):
    svc = ConversationService(db)
    c = await svc.human_takeover(conversation_id)
    return {"success": True, "data": c.to_dict(), "meta": {}}


@conv.post("/{conversation_id}/resume-ai")
async def resume_ai(conversation_id: str, db: AsyncSession = Depends(get_db)):
    svc = ConversationService(db)
    c = await svc.recover_ai(conversation_id)
    return {"success": True, "data": c.to_dict(), "meta": {}}


@conv.post("/{conversation_id}/pause")
async def pause_conversation(conversation_id: str, db: AsyncSession = Depends(get_db)):
    svc = ConversationService(db)
    c = await svc.set_mode(conversation_id, "PAUSED")
    return {"success": True, "data": c.to_dict(), "meta": {}}


ROUTERS.append(conv)


# --------------------------------------------------------------------------- #
# Orders (§12.4)
# --------------------------------------------------------------------------- #
orders = APIRouter(prefix="/orders", tags=["orders"])


@orders.get("")
async def list_orders(account_id: str, state: str | None = None, db: AsyncSession = Depends(get_db)):
    svc = OrderService(db)
    rows = await svc.list_for_account(account_id, state=state)
    return {"success": True, "data": [o.to_dict() for o in rows], "meta": {}}


@orders.get("/{order_id}")
async def get_order(order_id: str, db: AsyncSession = Depends(get_db)):
    svc = OrderService(db)
    o = await svc.get(order_id)
    if o is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"order {order_id} not found"}}
    return {"success": True, "data": o.to_dict(), "meta": {}}


@orders.post("/{order_id}/sync")
async def sync_order(order_id: str, db: AsyncSession = Depends(get_db)):
    svc = OrderService(db)
    o = await svc.get(order_id)
    if o is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"order {order_id} not found"}}
    o = await svc.sync_platform_state(o.account_id, o.platform_order_id)
    return {"success": True, "data": o.to_dict(), "meta": {}}


@orders.get("/{order_id}/history")
async def order_history(order_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(OrderStateHistory).where(OrderStateHistory.order_id == order_id).order_by(
        OrderStateHistory.created_at.asc()
    )
    res = await db.execute(stmt)
    rows = res.scalars().all()
    return {"success": True, "data": [h.to_dict() for h in rows], "meta": {}}


@orders.post("/{order_id}/test-fulfill")
async def test_fulfill(order_id: str, db: AsyncSession = Depends(get_db), idem: str | None = Depends(get_idempotency_key)):
    svc = FulfillmentService(db)
    f = await svc.reserve(order_id, idem_key=idem)
    return {"success": True, "data": f.to_dict(), "meta": {}}


@orders.post("/{order_id}/manual-reconcile")
async def manual_reconcile(
    order_id: str, platform_state: str | None = None, db: AsyncSession = Depends(get_db)
):
    """Compare one order against the platform snapshot (spec §9.11 / §12.4).

    ``platform_state`` overrides the last synced platform state. A detected
    ``FULFILLED_WITHOUT_PAID`` raises a P0 incident and trips the global
    fulfillment breaker inside the service.
    """
    svc = OrderService(db)
    o = await svc.get(order_id)
    if o is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"order {order_id} not found"}}
    exc = await ReconciliationService(db).reconcile_order(order_id, platform_state)
    return {
        "success": True,
        "data": {"order": o.to_dict(), "exception": exc.to_dict() if exc else None},
        "meta": {"reconciled": True, "diverged": exc is not None},
    }


ROUTERS.append(orders)


# --------------------------------------------------------------------------- #
# Policies (§12.5)
# --------------------------------------------------------------------------- #
policies = APIRouter(prefix="/policies", tags=["policies"])


@policies.get("")
async def list_policies(account_id: str, db: AsyncSession = Depends(get_db)):
    svc = PolicyService(db)
    rows = await svc.list_for_account(account_id)
    return {"success": True, "data": [p.to_dict() for p in rows], "meta": {}}


@policies.post("")
async def create_policy(body: PolicyCreate, db: AsyncSession = Depends(get_db), idem: str | None = Depends(get_idempotency_key)):
    svc = PolicyService(db)
    p = await svc.create_draft(body.account_id, body.policy, created_by="api")
    return {"success": True, "data": p.to_dict(), "meta": {}}


@policies.get("/{policy_id}")
async def get_policy(policy_id: str, db: AsyncSession = Depends(get_db)):
    svc = PolicyService(db)
    p = await svc.get(policy_id)
    if p is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"policy {policy_id} not found"}}
    return {"success": True, "data": p.to_dict(), "meta": {}}


@policies.post("/{policy_id}/validate")
async def validate_policy(policy_id: str, db: AsyncSession = Depends(get_db)):
    svc = PolicyService(db)
    p = await svc.get(policy_id)
    if p is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"policy {policy_id} not found"}}
    ok, errors = await svc.validate(p.policy_jsonb)
    return {"success": True, "data": {"ok": ok, "errors": errors}, "meta": {}}


@policies.post("/{policy_id}/publish")
async def publish_policy(policy_id: str, db: AsyncSession = Depends(get_db)):
    svc = PolicyService(db)
    p = await svc.publish(policy_id)
    return {"success": True, "data": p.to_dict(), "meta": {}}


ROUTERS.append(policies)


# --------------------------------------------------------------------------- #
# Incidents (§12.6)
# --------------------------------------------------------------------------- #
incidents = APIRouter(prefix="/incidents", tags=["incidents"])


@incidents.get("")
async def list_incidents(
    severity: str | None = None, status: str | None = None, account_id: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    svc = IncidentService(db)
    rows = await svc.list(severity=severity, status=status, account_id=account_id)
    return {"success": True, "data": [i.to_dict() for i in rows], "meta": {}}


@incidents.post("")
async def create_incident(body: dict, db: AsyncSession = Depends(get_db)):
    """Manually raise an incident (spec §10.5 "将会话加入异常队列", §10.9)."""
    svc = IncidentService(db)
    i = await svc.create(
        body.get("severity", "P2"),
        body.get("type", "MANUAL"),
        body.get("title", "人工上报异常"),
        account_id=body.get("account_id"),
        conversation_id=body.get("conversation_id"),
        order_id=body.get("order_id"),
        item_id=body.get("item_id"),
        details=body.get("details"),
        created_by=body.get("created_by", "operator"),
    )
    return {"success": True, "data": i.to_dict(), "meta": {}}


@incidents.get("/{incident_id}")
async def get_incident(incident_id: str, db: AsyncSession = Depends(get_db)):
    svc = IncidentService(db)
    i = await svc.get(incident_id)
    if i is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"incident {incident_id} not found"}}
    return {"success": True, "data": i.to_dict(), "meta": {}}


@incidents.post("/{incident_id}/acknowledge")
async def ack_incident(incident_id: str, db: AsyncSession = Depends(get_db)):
    svc = IncidentService(db)
    i = await svc.acknowledge(incident_id, by="api")
    return {"success": True, "data": i.to_dict(), "meta": {}}


@incidents.post("/{incident_id}/assign")
async def assign_incident(incident_id: str, body: dict, db: AsyncSession = Depends(get_db)):
    svc = IncidentService(db)
    i = await svc.assign(incident_id, body.get("assignee", "api"))
    return {"success": True, "data": i.to_dict(), "meta": {}}


@incidents.post("/{incident_id}/resolve")
async def resolve_incident(incident_id: str, body: dict, db: AsyncSession = Depends(get_db)):
    svc = IncidentService(db)
    i = await svc.resolve(incident_id, body.get("resolution", ""), by="api")
    return {"success": True, "data": i.to_dict(), "meta": {}}


@incidents.post("/{incident_id}/reopen")
async def reopen_incident(incident_id: str, db: AsyncSession = Depends(get_db)):
    svc = IncidentService(db)
    i = await svc.reopen(incident_id, by="api")
    return {"success": True, "data": i.to_dict(), "meta": {}}


ROUTERS.append(incidents)


# --------------------------------------------------------------------------- #
# Adapters (§12.7)
# --------------------------------------------------------------------------- #
adapters = APIRouter(prefix="/adapters", tags=["adapters"])


@adapters.get("")
async def list_adapters():
    return {"success": True, "data": AdapterRegistry.list_types(), "meta": {}}


@adapters.get("/{adapter_id}")
async def get_adapter(adapter_id: str):
    if adapter_id not in AdapterRegistry._adapters:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"adapter {adapter_id} not found"}}
    return {
        "success": True,
        "data": {"adapter_type": adapter_id, "capabilities": AdapterRegistry.capabilities(adapter_id)},
        "meta": {},
    }


@adapters.get("/{adapter_id}/health")
async def adapter_health(adapter_id: str):
    if adapter_id not in AdapterRegistry._adapters:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"adapter {adapter_id} not found"}}
    return {
        "success": True,
        "data": {"adapter_type": adapter_id, "capabilities": AdapterRegistry.capabilities(adapter_id)},
        "meta": {},
    }


ROUTERS.append(adapters)


# --------------------------------------------------------------------------- #
# Events & Audit (§12.8)
# --------------------------------------------------------------------------- #
ev = APIRouter(tags=["events"])


@ev.get("/events")
async def list_events(account_id: str, limit: int = 50, db: AsyncSession = Depends(get_db)):
    svc = EventService(db)
    rows = await svc.list_for_account(account_id, limit=limit)
    return {"success": True, "data": [e.to_dict() for e in rows], "meta": {}}


@ev.get("/events/{event_id}")
async def get_event(event_id: str, db: AsyncSession = Depends(get_db)):
    svc = EventService(db)
    e = await svc.get(event_id)
    if e is None:
        return {"success": False, "error": {"code": "NOT_FOUND", "message": f"event {event_id} not found"}}
    return {"success": True, "data": e.to_dict(), "meta": {}}


@ev.post("/events/{event_id}/reprocess")
async def reprocess_event(event_id: str, db: AsyncSession = Depends(get_db)):
    svc = EventService(db)
    e = await svc.mark_dispatched(event_id)
    return {"success": True, "data": e.to_dict(), "meta": {}}


@ev.get("/audit")
async def audit_log(
    account_id: str | None = None, action: str | None = None, limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    conds = []
    if account_id:
        conds.append(AuditLog.resource_id == account_id)
    if action:
        conds.append(AuditLog.action == action)
    stmt = select(AuditLog).where(*conds).order_by(AuditLog.created_at.desc()).limit(limit)
    res = await db.execute(stmt)
    rows = res.scalars().all()
    return {"success": True, "data": [r.to_dict() for r in rows], "meta": {}}


@ev.get("/metrics/summary")
async def metrics_summary(db: AsyncSession = Depends(get_db)):
    acct_n = (await db.execute(select(func.count()).select_from(XianyuAccount))).scalar_one()
    order_n = (await db.execute(select(func.count()).select_from(Order))).scalar_one()
    inc_n = (await db.execute(select(func.count()).select_from(Incident))).scalar_one()
    return {
        "success": True,
        "data": {"accounts": acct_n, "orders": order_n, "incidents": inc_n},
        "meta": {},
    }


ROUTERS.append(ev)
