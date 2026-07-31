"""Unit tests for PolicyService (spec §9.9).

Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401
from app.core.base import Base
from app.core.result import NotFoundError
from app.schemas.account import AccountCreate
from app.services.account_service import AccountService
from app.services.policy_service import PolicyService, DEFAULT_POLICY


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
async def policies(db):
    return PolicyService(db)


async def test_create_draft_versions(db, policies, account):
    p1 = await policies.create_draft(account.id, {"reply": {"min_confidence": 0.8}})
    p2 = await policies.create_draft(account.id, {"reply": {"min_confidence": 0.9}})
    assert p1.version == 1 and p2.version == 2
    assert p1.status == "DRAFT" and p2.status == "DRAFT"


async def test_publish_sets_status(db, policies, account):
    p = await policies.create_draft(account.id, DEFAULT_POLICY)
    published = await policies.publish(p.id)
    assert published.status == "PUBLISHED"
    assert published.published_at is not None


async def test_get_active_returns_highest_version(db, policies, account):
    p1 = await policies.create_draft(account.id, DEFAULT_POLICY)
    await policies.publish(p1.id)
    p2 = await policies.create_draft(account.id, DEFAULT_POLICY)
    await policies.publish(p2.id)
    active = await policies.get_active(account.id)
    assert active.id == p2.id


async def test_resolve_falls_back_to_default(db, policies, account):
    assert await policies.resolve(account.id) == DEFAULT_POLICY
    p = await policies.create_draft(account.id, {"reply": {"min_confidence": 0.5}})
    await policies.publish(p.id)
    assert (await policies.resolve(account.id))["reply"]["min_confidence"] == 0.5


async def test_validate_ok_and_bad(db, policies, account):
    ok, errors = await policies.validate(DEFAULT_POLICY)
    assert ok is True and errors == []
    bad_ok, bad_errors = await policies.validate({"reply": {"min_confidence": 5}})
    assert bad_ok is False
    assert any("min_confidence" in e for e in bad_errors)


async def test_record_decision(db, policies, account):
    # need a conversation; create via ConversationService is heavy — use raw id
    conv_id = "conv_x"
    d = await policies.record_decision(
        conv_id,
        model="gpt-4o",
        policy_version=1,
        prompt_version="p1",
        input_snapshot={"intent": "GREETING"},
        output={"text": "hi"},
        confidence=0.95,
        requires_human=False,
        action="REPLY",
    )
    assert d.model == "gpt-4o"
    assert d.policy_version == 1
    assert d.status == "CREATED"


async def test_may_auto_reply_confidence_gate(db, policies, account):
    pol = DEFAULT_POLICY
    allow, _ = policies.may_auto_reply(pol, confidence=0.9, intent="GREETING")
    assert allow is True
    deny, reason = policies.may_auto_reply(pol, confidence=0.5, intent="GREETING")
    assert deny is False and "confidence" in reason


async def test_may_auto_reply_human_takeover_on(db, policies, account):
    pol = DEFAULT_POLICY
    deny, reason = policies.may_auto_reply(pol, confidence=0.99, intent="REFUND_REQUEST")
    assert deny is False and "human_takeover_on" in reason


async def test_may_auto_reply_always_human_intents(db, policies, account):
    pol = DEFAULT_POLICY
    deny, _ = policies.may_auto_reply(pol, confidence=0.99, intent="LEGAL_OR_LICENSE")
    assert deny is False


async def test_publish_missing_raises(db, policies):
    with pytest.raises(NotFoundError):
        await policies.publish("missing")
