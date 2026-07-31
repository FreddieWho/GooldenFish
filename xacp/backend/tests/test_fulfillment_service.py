"""Unit tests for FulfillmentService (spec §9.8).

Run with: pytest tests/test_fulfillment_service.py
Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401  (register models on Base.metadata)
from app.core.base import Base
from app.core.constants import FulfillmentState, OrderState
from app.core.result import CircuitOpenError, ForbiddenError, NotFoundError, ValidationError
from app.core.state_machine import InvalidTransitionError
from app.schemas.account import AccountCreate
from app.schemas.fulfillment import FulfillmentReserve
from app.schemas.item import ItemCreate
from app.schemas.order import OrderCreate
from app.services.account_service import AccountService
from app.services.fulfillment_service import FulfillmentService
from app.services.item_service import ItemService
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


@pytest_asyncio.fixture
async def ful_svc(db):
    return FulfillmentService(db)


async def _paid_test_order(db, account, order_svc, *, platform_order_id="po_1"):
    # a test item on the test whitelist, bound to the order
    item = await ItemService(db).create_draft(
        account.id,
        ItemCreate(title="test item", price=99.0, is_test_item=True, platform_item_id="pi_1"),
    )
    order = await order_svc.create(
        account.id,
        OrderCreate(
            platform_order_id=platform_order_id,
            platform_item_id="pi_1",
            buyer_platform_id="b1",
            amount=99.0,
        ),
    )
    await order_svc.mark_paid(order.id)  # sets paid_at, state PAID
    return order


# === Reserve / eligibility ===

async def test_reserve_creates_reserved_record(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    f = await ful_svc.reserve(
        order.id, FulfillmentReserve(content={"code": "TEST-001"})
    )
    assert f.state == FulfillmentState.RESERVED.value
    assert f.fulfillment_version == 1
    assert f.reserved_at is not None
    assert f.idempotency_key  # deterministic key set


async def test_reserve_idempotent_by_order_version(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    a = await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "A"}))
    b = await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "B"}))
    assert a.id == b.id  # same (order, version) -> same record


async def test_reserve_blocks_when_writes_disabled(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await AccountService(db).set_write_enabled(account.id, False)
    with pytest.raises(ForbiddenError) as ei:
        await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    assert "account_writes_disabled" in ei.value.details["issues"]


async def test_reserve_blocks_when_order_not_paid(db, ful_svc, order_svc, account):
    # order created but never marked paid
    await ItemService(db).create_draft(
        account.id, ItemCreate(title="t", price=99.0, is_test_item=True, platform_item_id="pi_2")
    )
    order = await order_svc.create(
        account.id,
        OrderCreate(platform_order_id="po_np", platform_item_id="pi_2", buyer_platform_id="b1", amount=99.0),
    )
    with pytest.raises(ForbiddenError) as ei:
        await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    assert "order_not_paid" in ei.value.details["issues"]


async def test_reserve_blocks_when_item_not_test(db, ful_svc, order_svc, account):
    # create_draft has its own is_test_item kwarg (defaults True) which overrides the schema field
    await ItemService(db).create_draft(
        account.id, ItemCreate(title="real", price=99.0, platform_item_id="pi_real"), is_test_item=False
    )
    order = await order_svc.create(
        account.id,
        OrderCreate(platform_order_id="po_real", platform_item_id="pi_real", buyer_platform_id="b1", amount=99.0),
    )
    await order_svc.mark_paid(order.id)
    with pytest.raises(ForbiddenError) as ei:
        await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    assert "item_not_test_whitelisted" in ei.value.details["issues"]


async def test_reserve_blocks_when_refund_state(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await order_svc.request_refund(order.id, actor_id="owner")
    with pytest.raises(ForbiddenError) as ei:
        await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    assert "order_in_refund_or_closed" in ei.value.details["issues"]


async def test_reserve_blocks_when_circuit_open(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await AccountService(db).open_circuit(
        account.id, capability="ORDER_FULFILLMENT", reason="risk", actor_id="owner"
    )
    with pytest.raises(ForbiddenError) as ei:
        await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    assert "circuit_open" in ei.value.details["issues"]


# === Send / confirm ===

async def test_send_and_confirm_happy_path(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "TEST-001"}))
    sent = await ful_svc.send(order.id)
    assert sent.state == FulfillmentState.SENT.value
    assert sent.platform_message_id is not None
    assert sent.sent_at is not None
    assert sent.attempt_count == 1
    confirmed = await ful_svc.confirm(order.id)
    assert confirmed.state == FulfillmentState.CONFIRMED.value
    assert confirmed.confirmed_at is not None


async def test_send_idempotent_when_already_sent(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    first = await ful_svc.send(order.id)
    second = await ful_svc.send(order.id)
    assert first.id == second.id
    assert second.attempt_count == 1  # not re-sent


async def test_send_blocked_by_circuit(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    await AccountService(db).open_circuit(
        account.id, capability="ORDER_FULFILLMENT", reason="risk", actor_id="owner"
    )
    with pytest.raises(CircuitOpenError):
        await ful_svc.send(order.id)


# === Exactly-once / duplicate prevention ===

async def test_duplicate_delivery_blocked_after_confirmed(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    await ful_svc.send(order.id)
    await ful_svc.confirm(order.id)
    # a second version attempt must be blocked (already fulfilled)
    with pytest.raises(ForbiddenError) as ei:
        await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "Y"}, fulfillment_version=2))
    assert "already_fulfilled" in ei.value.details["issues"]
    # and an audit record of the blocked duplicate exists
    stmt = select(models.AuditLog).where(
        models.AuditLog.action == "DUPLICATE_FULFILLMENT_BLOCKED",
        models.AuditLog.resource_id == order.id,
    )
    res = await db.execute(stmt)
    assert res.scalar_one_or_none() is not None
    # only one fulfillment record ever created
    assert len(await ful_svc.list_for_order(order.id)) == 1


# === Retry / fail ===

async def test_retry_after_retryable_failure(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    await ful_svc.send(order.id)
    # simulate adapter failure during a re-send: put back to SENDING then fail
    f = await ful_svc.get_for_order(order.id)
    f.state = FulfillmentState.SENDING.value  # simulate in-flight failure context
    await db.flush()
    await ful_svc.fail(order.id, reason="timeout", retryable=True)
    f2 = await ful_svc.get_for_order(order.id)
    assert f2.state == FulfillmentState.FAILED_RETRYABLE.value
    retried = await ful_svc.retry(order.id)
    assert retried.state == FulfillmentState.SENT.value
    assert retried.attempt_count >= 2


async def test_fail_final_is_terminal(db, ful_svc, order_svc, account):
    order = await _paid_test_order(db, account, order_svc)
    await ful_svc.reserve(order.id, FulfillmentReserve(content={"code": "X"}))
    await ful_svc.send(order.id)
    f = await ful_svc.get_for_order(order.id)
    f.state = FulfillmentState.SENDING.value
    await db.flush()
    await ful_svc.fail(order.id, reason="permanent", retryable=False)
    f2 = await ful_svc.get_for_order(order.id)
    assert f2.state == FulfillmentState.FAILED_FINAL.value
    with pytest.raises(InvalidTransitionError):
        # cannot retry from FAILED_FINAL
        await ful_svc.confirm(order.id)


# === Reads / not found ===

async def test_get_returns_none_for_missing(ful_svc):
    assert await ful_svc.get("missing") is None


async def test_send_not_found_raises(db, ful_svc, account, order_svc):
    order = await _paid_test_order(db, account, order_svc)
    with pytest.raises(NotFoundError):
        await ful_svc.send(order.id, fulfillment_version=99)
