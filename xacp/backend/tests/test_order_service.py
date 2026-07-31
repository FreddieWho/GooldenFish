"""Unit tests for OrderService (spec §9.x, §11.x).

Run with: pytest tests/test_order_service.py
Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401  (register models on Base.metadata)
from app.core.base import Base
from app.core.constants import OrderState
from app.core.result import CircuitOpenError, ForbiddenError, NotFoundError
from app.core.state_machine import InvalidTransitionError
from app.schemas.account import AccountCreate
from app.schemas.order import OrderCreate
from app.services.account_service import AccountService
from app.services.order_service import OrderService


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def account(db):
    svc = AccountService(db)
    acct = await svc.create(AccountCreate(name="acc", adapter_type="goofish"))
    await svc.set_write_enabled(acct.id, True)
    return acct


@pytest_asyncio.fixture
async def order_svc(db):
    return OrderService(db)


async def _make_order(order_svc, account, platform_order_id="po_1", amount=100.0):
    return await order_svc.create(
        account.id, OrderCreate(platform_order_id=platform_order_id, amount=amount)
    )


# === CRUD ===

async def test_create_and_dedup_by_platform_order_id(db, order_svc, account):
    o1 = await _make_order(order_svc, account, "po_x")
    o2 = await order_svc.create(account.id, OrderCreate(platform_order_id="po_x", amount=50.0))
    assert o1.id == o2.id  # dedup: same platform order id
    assert float(o2.amount) == 100.0  # first write wins


async def test_get_returns_none_for_missing(order_svc):
    assert await order_svc.get("missing") is None


async def test_list_for_account_with_state_filter(db, order_svc, account):
    await _make_order(order_svc, account, "po_1")
    await _make_order(order_svc, account, "po_2")
    assert len(await order_svc.list_for_account(account.id)) == 2
    assert len(await order_svc.list_for_account(account.id, state=OrderState.DISCOVERED.value)) == 2


# === Event-first sync from platform ===

async def test_sync_creates_order_if_missing(db, order_svc, account):
    o = await order_svc.sync_platform_state(
        account.id, "po_sync", "PAID", amount=200.0, source_event_id="e1"
    )
    assert o.platform_order_id == "po_sync"
    assert o.state == OrderState.PAID.value
    assert o.paid_at is not None


async def test_sync_dedup_by_source_event_id(db, order_svc, account):
    o1 = await order_svc.sync_platform_state(account.id, "po_d", "PAID", source_event_id="ev1")
    o2 = await order_svc.sync_platform_state(account.id, "po_d", "PAID", source_event_id="ev1")
    assert o1.id == o2.id
    assert len(await order_svc.list_for_account(account.id)) == 1


async def test_sync_promotes_existing_discovered_order(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_p")
    synced = await order_svc.sync_platform_state(account.id, "po_p", "FULFILLED", source_event_id="e2")
    assert synced.id == o.id
    assert synced.state == OrderState.FULFILLED.value
    assert synced.fulfilled_at is not None


# === Local lifecycle advances ===

async def test_mark_paid_promotes_and_sets_paid_at(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_mp")
    await order_svc.mark_paid(o.id)
    refreshed = await order_svc.get(o.id)
    assert refreshed.state == OrderState.PAID.value
    assert refreshed.paid_at is not None


async def test_begin_fulfillment_and_mark_fulfilled(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_bf")
    await order_svc.mark_paid(o.id)
    await order_svc.begin_fulfillment(o.id)
    await order_svc.mark_fulfilled(o.id)
    refreshed = await order_svc.get(o.id)
    assert refreshed.state == OrderState.FULFILLED.value
    assert refreshed.fulfilled_at is not None


# === Confirm delivery (platform write: guards + idempotency) ===

async def test_confirm_delivery_advances_to_completed(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_cd")
    await order_svc.mark_paid(o.id)
    await order_svc.mark_fulfilled(o.id)
    done = await order_svc.confirm_delivery(o.id, actor_id="owner")
    assert done.state == OrderState.COMPLETED.value


async def test_confirm_delivery_idempotent(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_cdi")
    await order_svc.mark_fulfilled(o.id)
    first = await order_svc.confirm_delivery(o.id, actor_id="owner")
    second = await order_svc.confirm_delivery(o.id, actor_id="owner")
    assert first.id == second.id
    assert second.state == OrderState.COMPLETED.value


async def test_confirm_delivery_blocked_when_writes_disabled(db, order_svc, account):
    acct_svc = AccountService(db)
    await acct_svc.set_write_enabled(account.id, False)
    o = await _make_order(order_svc, account, "po_cdw")
    await order_svc.mark_fulfilled(o.id)
    with pytest.raises(ForbiddenError):
        await order_svc.confirm_delivery(o.id)


async def test_confirm_delivery_blocked_by_circuit(db, order_svc, account):
    acct_svc = AccountService(db)
    await acct_svc.open_circuit(
        account.id, capability="ORDER_CONFIRM_DELIVERY", reason="risk", actor_id="owner"
    )
    o = await _make_order(order_svc, account, "po_cdc")
    await order_svc.mark_fulfilled(o.id)
    with pytest.raises(CircuitOpenError):
        await order_svc.confirm_delivery(o.id)


# === Refund flow ===

async def test_request_refund_transitions_to_refund_requested(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_rr")
    await order_svc.mark_paid(o.id)
    r = await order_svc.request_refund(o.id, actor_id="owner", reason="buyer asked")
    assert r.state == OrderState.REFUND_REQUESTED.value
    assert r.refund_state == OrderState.REFUND_REQUESTED.value


async def test_request_refund_idempotent(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_rri")
    await order_svc.mark_paid(o.id)
    first = await order_svc.request_refund(o.id, actor_id="owner")
    second = await order_svc.request_refund(o.id, actor_id="owner")
    assert first.id == second.id
    assert second.state == OrderState.REFUND_REQUESTED.value


async def test_confirm_refund_reaches_refunded(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_cr")
    await order_svc.mark_paid(o.id)
    await order_svc.request_refund(o.id, actor_id="owner")
    r = await order_svc.confirm_refund(o.id, actor_id="owner")
    assert r.state == OrderState.REFUNDED.value
    assert r.refund_state == OrderState.REFUNDED.value


async def test_refund_blocked_by_circuit(db, order_svc, account):
    acct_svc = AccountService(db)
    await acct_svc.open_circuit(account.id, capability="ORDER_REFUND", reason="risk", actor_id="owner")
    o = await _make_order(order_svc, account, "po_rbc")
    await order_svc.mark_paid(o.id)
    with pytest.raises(CircuitOpenError):
        await order_svc.request_refund(o.id)


# === Cancel ===

async def test_cancel_from_pending_payment(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_cc")
    await order_svc.mark_paid(o.id)
    c = await order_svc.cancel(o.id, actor_id="owner")
    assert c.state == OrderState.CANCELLED.value


async def test_cancel_from_terminal_state_raises(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_ct")
    await order_svc.mark_fulfilled(o.id)
    await order_svc.confirm_delivery(o.id)
    # COMPLETED -> CANCELLED is not allowed
    with pytest.raises(InvalidTransitionError):
        await order_svc.cancel(o.id)


# === Audit / history ===

async def test_state_history_recorded(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_h")
    await order_svc.mark_paid(o.id)
    stmt = select(func.count(models.OrderStateHistory.id)).where(
        models.OrderStateHistory.order_id == o.id
    )
    res = await db.execute(stmt)
    # mark_paid promotes DISCOVERED -> PENDING_PAYMENT -> PAID (2 history rows)
    assert res.scalar_one() >= 2


async def test_order_operation_recorded_on_confirm(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_op")
    await order_svc.mark_fulfilled(o.id)
    await order_svc.confirm_delivery(o.id)
    stmt = select(func.count(models.OrderOperation.id)).where(
        models.OrderOperation.order_id == o.id,
        models.OrderOperation.operation_type == "CONFIRM_DELIVERY",
        models.OrderOperation.status == "SUCCEEDED",
    )
    res = await db.execute(stmt)
    assert res.scalar_one() == 1


async def test_sync_conflict_records_audit(db, order_svc, account):
    o = await _make_order(order_svc, account, "po_conf")
    await order_svc.mark_fulfilled(o.id)
    await order_svc.confirm_delivery(o.id)  # -> COMPLETED
    # platform now reports an earlier state (backward) -> conflict; local state kept (spec §9.7)
    await order_svc.sync_platform_state(account.id, "po_conf", "WAIT_BUYER_PAY", source_event_id="ec")
    refreshed = await order_svc.get(o.id)
    assert refreshed.state == OrderState.COMPLETED.value
    stmt = select(models.AuditLog).where(
        models.AuditLog.action == "ORDER_SYNC_CONFLICT",
        models.AuditLog.resource_id == o.id,
    )
    res = await db.execute(stmt)
    assert res.scalar_one_or_none() is not None
