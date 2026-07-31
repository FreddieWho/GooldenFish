"""Unit tests for OutboxService & OutboxWorker (spec §15).

Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401
from app.core.base import Base
from app.core.constants import OutboxState
from app.core.result import NotFoundError
from app.core.state_machine import InvalidTransitionError
from app.schemas.account import AccountCreate
from app.services.account_service import AccountService
from app.services.outbox_service import OutboxService, OutboxWorker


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
    return acct


@pytest_asyncio.fixture
async def outbox(db):
    return OutboxService(db)


async def test_enqueue_persists_pending(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {"text": "hi"}, account.id)
    assert a.state == OutboxState.PENDING.value
    assert a.attempt_count == 0


async def test_enqueue_idempotent_by_key(db, outbox, account):
    key = "idem_1"
    a1 = await outbox.enqueue("SEND_MESSAGE", {"x": 1}, account.id, idempotency_key=key)
    a2 = await outbox.enqueue("SEND_MESSAGE", {"x": 2}, account.id, idempotency_key=key)
    assert a1.id == a2.id
    assert a2.payload_jsonb == {"x": 1}


async def test_enqueue_generates_key_when_absent(db, outbox, account):
    a1 = await outbox.enqueue("PUBLISH_ITEM", {}, account.id)
    a2 = await outbox.enqueue("PUBLISH_ITEM", {}, account.id)
    assert a1.idempotency_key != a2.idempotency_key


async def test_claim_selects_pending(db, outbox, account):
    await outbox.enqueue("SEND_MESSAGE", {}, account.id)
    await outbox.enqueue("DELIVER", {}, account.id)
    claimed = await outbox.claim(limit=10)
    assert len(claimed) == 2
    assert all(c.state == OutboxState.CLAIMED.value for c in claimed)


async def test_claim_respects_run_at(db, outbox, account):
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    await outbox.enqueue("SEND_MESSAGE", {}, account.id, run_at=future)
    claimed = await outbox.claim(limit=10)
    assert claimed == []  # not due yet


async def test_claim_respects_limit(db, outbox, account):
    for i in range(5):
        await outbox.enqueue("SEND_MESSAGE", {"i": i}, account.id)
    claimed = await outbox.claim(limit=2)
    assert len(claimed) == 2


async def test_mark_executing_then_succeed(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {}, account.id)
    claimed = await outbox.claim(limit=1)
    a = claimed[0]
    a = await outbox.mark_executing(a.id)
    assert a.state == OutboxState.EXECUTING.value
    a = await outbox.succeed(a.id)
    assert a.state == OutboxState.SUCCEEDED.value
    assert a.completed_at is not None


async def test_fail_retryable_backoff(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {}, account.id)
    await outbox.claim(limit=1)
    a = await outbox.fail(a.id, error_type="NETWORK_ERROR")
    assert a.state == OutboxState.FAILED_RETRYABLE.value
    assert a.attempt_count == 1
    assert a.next_attempt_at is not None
    # retryable failure can be re-claimed once the backoff window has elapsed
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    reclaimed = await outbox.claim(limit=1, now=future)
    assert len(reclaimed) == 1


async def test_fail_final_on_risk_control(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {}, account.id)
    await outbox.claim(limit=1)
    a = await outbox.fail(a.id, error_type="RISK_CONTROL")
    assert a.state == OutboxState.FAILED_FINAL.value
    assert a.next_attempt_at is None
    # final failures are never re-claimed
    assert await outbox.claim(limit=1) == []


async def test_fail_unknown_marks_verify_retryable(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {}, account.id)
    await outbox.claim(limit=1)
    a = await outbox.fail(a.id, error_type="UNKNOWN")
    assert a.state == OutboxState.FAILED_RETRYABLE.value  # requires platform verification


async def test_block_by_circuit_and_unblock(db, outbox, account):
    a = await outbox.enqueue("DELIVER", {}, account.id)
    a = await outbox.block_by_circuit(a.id)
    assert a.state == OutboxState.BLOCKED_BY_CIRCUIT.value
    assert await outbox.claim(limit=1) == []
    a = await outbox.unblock(a.id)
    assert a.state == OutboxState.PENDING.value
    assert len(await outbox.claim(limit=1)) == 1


async def test_succeed_missing_raises_not_found(db, outbox):
    with pytest.raises(NotFoundError):
        await outbox.succeed("missing")


async def test_invalid_transition_rejected(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {}, account.id)
    await outbox.claim(limit=1)
    await outbox.mark_executing(a.id)
    await outbox.succeed(a.id)
    # cannot move a SUCCEEDED action back to EXECUTING
    with pytest.raises(InvalidTransitionError):
        await outbox.mark_executing(a.id)


async def test_worker_executes_success(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {"text": "hi"}, account.id)

    async def handler(payload, action):
        return "ok"

    worker = OutboxWorker(outbox, handlers={"SEND_MESSAGE": handler})
    processed = await worker.step(batch=10)
    assert processed == 1
    done = await outbox.get(a.id)
    assert done.state == OutboxState.SUCCEEDED.value


async def test_worker_classifies_failure(db, outbox, account):
    a = await outbox.enqueue("SEND_MESSAGE", {}, account.id)

    class AdapterErr(Exception):
        error_type = "RATE_LIMITED"

    async def handler(payload, action):
        raise AdapterErr("rate limited")

    worker = OutboxWorker(outbox, handlers={"SEND_MESSAGE": handler})
    await worker.step(batch=10)
    done = await outbox.get(a.id)
    assert done.state == OutboxState.FAILED_RETRYABLE.value
    assert done.last_error.startswith("rate limited")


async def test_worker_no_handler_marks_final(db, outbox, account):
    a = await outbox.enqueue("UNKNOWN_ACTION", {}, account.id)
    worker = OutboxWorker(outbox, handlers={})
    await worker.step(batch=10)
    done = await outbox.get(a.id)
    assert done.state == OutboxState.FAILED_FINAL.value
