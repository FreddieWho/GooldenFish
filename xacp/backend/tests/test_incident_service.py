"""Unit tests for IncidentService (spec §10.9, §9.11).

Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401
from app.core.base import Base
from app.core.constants import CircuitScope, IncidentSeverity, IncidentStatus
from app.core.result import NotFoundError
from app.core.state_machine import InvalidTransitionError
from app.schemas.account import AccountCreate
from app.services.account_service import AccountService
from app.services.circuit_service import CircuitService
from app.services.incident_service import IncidentService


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
    return await svc.create(AccountCreate(name="acc", adapter_type="goofish"))


@pytest_asyncio.fixture
async def incidents(db):
    return IncidentService(db)


async def test_create_open(db, incidents, account):
    inc = await incidents.create(
        IncidentSeverity.P2.value, "MESSAGE_GAP", "missed a message", account_id=account.id
    )
    assert inc.status == IncidentStatus.OPEN.value
    assert inc.severity == IncidentSeverity.P2.value


async def test_p0_creates_and_pauses_automation(db, incidents, account):
    inc = await incidents.create(
        IncidentSeverity.P0.value, "WRONG_FULFILLMENT", "shipped wrong item", account_id=account.id
    )
    assert inc.severity == IncidentSeverity.P0.value
    open_ = await CircuitService(db).is_open(CircuitScope.ACCOUNT.value, scope_id=account.id)
    assert open_ is True  # automation paused


async def test_p2_does_not_pause_automation(db, incidents, account):
    await incidents.create(
        IncidentSeverity.P2.value, "MESSAGE_GAP", "missed a message", account_id=account.id
    )
    open_ = await CircuitService(db).is_open(CircuitScope.ACCOUNT.value, scope_id=account.id)
    assert open_ is False


async def test_lifecycle_open_to_closed(db, incidents, account):
    inc = await incidents.create(IncidentSeverity.P1.value, "ORDER_CONFLICT", "mismatch", account_id=account.id)
    await incidents.acknowledge(inc.id, by="op1")
    await incidents.assign(inc.id, "op2")
    assert (await incidents.get(inc.id)).status == IncidentStatus.ASSIGNED.value
    await incidents.resolve(inc.id, "fixed via manual resync", by="op2")
    assert (await incidents.get(inc.id)).status == IncidentStatus.RESOLVED.value
    await incidents.close(inc.id, by="op1")
    assert (await incidents.get(inc.id)).status == IncidentStatus.CLOSED.value


async def test_close_p1_reopens_circuit(db, incidents, account):
    inc = await incidents.create(IncidentSeverity.P1.value, "ORDER_CONFLICT", "mismatch", account_id=account.id)
    assert await CircuitService(db).is_open(CircuitScope.ACCOUNT.value, scope_id=account.id) is True
    await incidents.resolve(inc.id, "ok")
    await incidents.close(inc.id)
    assert await CircuitService(db).is_open(CircuitScope.ACCOUNT.value, scope_id=account.id) is False


async def test_reopen_reopens_circuit(db, incidents, account):
    inc = await incidents.create(IncidentSeverity.P1.value, "ORDER_CONFLICT", "mismatch", account_id=account.id)
    await incidents.resolve(inc.id, "ok")
    await incidents.close(inc.id)
    assert await CircuitService(db).is_open(CircuitScope.ACCOUNT.value, scope_id=account.id) is False
    await incidents.reopen(inc.id)
    assert (await incidents.get(inc.id)).status == IncidentStatus.REOPENED.value
    assert await CircuitService(db).is_open(CircuitScope.ACCOUNT.value, scope_id=account.id) is True


async def test_invalid_transition_rejected(db, incidents, account):
    inc = await incidents.create(IncidentSeverity.P3.value, "SYNC_FAIL", "minor")
    # OPEN -> RESOLVED is allowed, but RESOLVED -> OPEN is not
    await incidents.resolve(inc.id, "ok")
    with pytest.raises(InvalidTransitionError):
        await incidents.acknowledge(inc.id)


async def test_list_filters(db, incidents, account):
    await incidents.create(IncidentSeverity.P0.value, "LEAK", "x", account_id=account.id)
    await incidents.create(IncidentSeverity.P2.value, "GAP", "y", account_id=account.id)
    p0 = await incidents.list(severity=IncidentSeverity.P0.value)
    assert len(p0) == 1
    all_open = await incidents.list(status=IncidentStatus.OPEN.value)
    assert len(all_open) == 2


async def test_get_missing_returns_none(db, incidents):
    assert await incidents.get("missing") is None


async def test_assign_missing_raises(db, incidents):
    with pytest.raises(NotFoundError):
        await incidents.assign("missing", "op1")
