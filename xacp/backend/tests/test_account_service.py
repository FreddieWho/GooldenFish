"""Unit tests for AccountService (spec §9.1, §18.1).

Run with: pytest tests/test_account_service.py
Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401  (register models on Base.metadata)
from app.core.base import Base
from app.core.constants import AccountStatus, CircuitState
from app.core.result import NotFoundError, ForbiddenError
from app.core.state_machine import InvalidTransitionError
from app.schemas.account import AccountCreate
from app.services.account_service import AccountService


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
async def svc(db) -> AccountService:
    return AccountService(db)


async def _make(svc: AccountService):
    return await svc.create(
        AccountCreate(name="test-acct", adapter_type="goofish", automation_enabled=True),
        actor_id="owner_1",
    )


async def test_create_defaults_to_disabled(db, svc):
    acct = await _make(svc)
    assert acct.status == AccountStatus.DISABLED.value
    assert acct.write_enabled is False
    assert acct.id


async def test_status_transition_happy_path(db, svc):
    acct = await _make(svc)
    await svc.start(acct.id)
    assert (await svc.get(acct.id)).status == AccountStatus.STARTING.value
    await svc.change_status(acct.id, AccountStatus.HEALTHY.value)
    assert (await svc.get(acct.id)).status == AccountStatus.HEALTHY.value


async def test_status_transition_invalid_blocked(db, svc):
    acct = await _make(svc)
    # DISABLED -> HEALTHY is not an allowed transition
    with pytest.raises(InvalidTransitionError):
        await svc.change_status(acct.id, AccountStatus.HEALTHY.value)


async def test_get_and_list(db, svc):
    acct = await _make(svc)
    assert await svc.get(acct.id) is not None
    assert await svc.get("nonexistent") is None
    all_accts = await svc.list()
    assert len(all_accts) == 1
    disabled = await svc.list(status=AccountStatus.DISABLED.value)
    assert len(disabled) == 1


async def test_import_cookie_encrypts(db, svc):
    acct = await _make(svc)
    cred = await svc.import_cookie(acct.id, "secret_cookie_xyz", actor_id="owner_1")
    # Encrypted value must not equal plaintext
    assert cred.encrypted_value != "secret_cookie_xyz"
    assert cred.credential_type == "COOKIE"
    # Verify round-trip decrypt via security util
    from app.core.security import decrypt_credential

    assert decrypt_credential(cred.encrypted_value) == "secret_cookie_xyz"


async def test_write_enabled_blocked_in_auth_required(db, svc):
    acct = await _make(svc)
    await svc.start(acct.id)  # DISABLED -> STARTING
    await svc.change_status(acct.id, AccountStatus.AUTH_REQUIRED.value)  # STARTING -> AUTH_REQUIRED
    with pytest.raises(ForbiddenError):
        await svc.set_write_enabled(acct.id, True)
    # Disabling is always allowed
    await svc.set_write_enabled(acct.id, False)
    assert (await svc.get(acct.id)).write_enabled is False


async def test_circuit_open_close(db, svc):
    acct = await _make(svc)
    await svc.open_circuit(acct.id, capability="ITEM_PUBLISH", reason="RISK", actor_id="owner_1")
    assert await svc.circuit_is_open(acct.id, capability="ITEM_PUBLISH") is True
    # Different capability is unaffected
    assert await svc.circuit_is_open(acct.id, capability="MESSAGE_SEND") is False
    await svc.close_circuit(acct.id, capability="ITEM_PUBLISH", actor_id="owner_1")
    assert await svc.circuit_is_open(acct.id, capability="ITEM_PUBLISH") is False


async def test_audit_trail_written(db, svc):
    acct = await _make(svc)
    from sqlalchemy import select
    from app.models.audit import AuditLog

    res = await db.execute(select(AuditLog).where(AuditLog.action == "ACCOUNT_CREATE"))
    assert res.scalar_one_or_none() is not None
