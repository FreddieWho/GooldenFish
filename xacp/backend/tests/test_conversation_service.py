"""Unit tests for ConversationService & MessageService (spec §9.5, §11.6, §11.7).

Run with: pytest tests/test_conversation_service.py
Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401  (register models on Base.metadata)
from app.core.base import Base
from app.core.constants import ConversationMode, MessageDirection, MessageSenderType
from app.core.result import CircuitOpenError, ForbiddenError, NotFoundError, ValidationError
from app.core.state_machine import InvalidTransitionError
from app.schemas.account import AccountCreate
from app.schemas.conversation import ConversationCreate, MessageIngest, MessageSend
from app.services.account_service import AccountService
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.models.conversation import Message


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
async def conv_svc(db, account):
    return ConversationService(db)


@pytest_asyncio.fixture
async def msg_svc(db, account):
    return MessageService(db)


@pytest_asyncio.fixture
async def conversation(conv_svc, account):
    return await conv_svc.create(account.id, ConversationCreate(buyer_platform_id="buyer_1"))


async def _ingest(msg_svc, conversation_id, text="hi", platform_message_id="m1",
                 sender_type="BUYER", direction="INBOUND"):
    return await msg_svc.ingest(
        conversation_id,
        MessageIngest(platform_message_id=platform_message_id, direction=direction,
                      sender_type=sender_type, content={"text": text}),
    )


# === Conversation ===

async def test_create_conversation_defaults(db, conv_svc, account):
    conv = await conv_svc.create(account.id, ConversationCreate())
    assert conv.mode == ConversationMode.AI_ACTIVE.value
    assert conv.auto_reply_enabled is True


async def test_set_mode_validates(db, conv_svc, conversation):
    conv = await conv_svc.set_mode(conversation.id, ConversationMode.RULE_ONLY.value)
    assert conv.mode == ConversationMode.RULE_ONLY.value
    # RULE_ONLY -> HUMAN_ACTIVE is a valid transition
    await conv_svc.set_mode(conversation.id, ConversationMode.HUMAN_ACTIVE.value)
    # a bogus mode string is rejected
    with pytest.raises(InvalidTransitionError):
        await conv_svc.set_mode(conversation.id, "NONSENSE")


async def test_human_takeover_and_recover(db, conv_svc, conversation, account):
    taken = await conv_svc.human_takeover(conversation.id, actor_id="owner", reason="refund")
    assert taken.mode == ConversationMode.HUMAN_ACTIVE.value
    assert taken.human_takeover_by == "owner"
    assert taken.human_takeover_at is not None
    # recover_ai requires HUMAN_ACTIVE currently
    recovered = await conv_svc.recover_ai(conversation.id, actor_id="owner")
    assert recovered.mode == ConversationMode.AI_ACTIVE.value
    assert recovered.human_takeover_by is None


async def test_recover_ai_requires_human_active(db, conv_svc, conversation):
    with pytest.raises(ValidationError):
        await conv_svc.recover_ai(conversation.id)


async def test_bind_and_auto_reply(db, conv_svc, conversation):
    bound = await conv_svc.bind(conversation.id, item_id="item_1", order_id="order_1")
    assert bound.item_id == "item_1"
    assert bound.order_id == "order_1"
    await conv_svc.set_auto_reply(conversation.id, False)
    assert (await conv_svc.get(conversation.id)).auto_reply_enabled is False


# === Message ingest / dedup ===

async def test_ingest_creates_message(db, msg_svc, conversation):
    msg = await _ingest(msg_svc, conversation.id, text="hello", platform_message_id="m1")
    assert msg.direction == MessageDirection.INBOUND.value
    assert msg.sender_type == MessageSenderType.BUYER.value
    assert msg.status == "RECEIVED"
    assert msg.content_jsonb["text"] == "hello"


async def test_ingest_dedup_by_platform_message_id(db, msg_svc, conversation):
    first = await _ingest(msg_svc, conversation.id, text="a", platform_message_id="m1")
    second = await _ingest(msg_svc, conversation.id, text="b", platform_message_id="m1")
    assert first.id == second.id  # duplicate collapsed
    assert second.content_jsonb["text"] == "a"
    all_msgs = await msg_svc.list_for_conversation(conversation.id)
    assert len(all_msgs) == 1


async def test_ingest_triggers_takeover_on_risk_keyword(db, msg_svc, conv_svc, conversation):
    await _ingest(msg_svc, conversation.id, text="我要申请退款", platform_message_id="m1")
    assert (await conv_svc.get(conversation.id)).mode == ConversationMode.HUMAN_ACTIVE.value


async def test_ingest_no_takeover_when_already_human(db, msg_svc, conv_svc, conversation):
    await conv_svc.human_takeover(conversation.id, actor_id="owner")
    # further risk keywords must NOT flip mode (already human)
    await _ingest(msg_svc, conversation.id, text="还要投诉", platform_message_id="m2")
    assert (await conv_svc.get(conversation.id)).mode == ConversationMode.HUMAN_ACTIVE.value


# === Message send / guards ===

async def test_send_human_reply_when_ai_active(db, msg_svc, conversation):
    sent = await msg_svc.send(conversation.id, MessageSend(content={"text": "hi"}, automated=False))
    assert sent.direction == MessageDirection.OUTBOUND.value
    assert sent.sender_type == MessageSenderType.SELLER.value
    assert sent.status == "SENT"


async def test_send_ai_reply_when_ai_active(db, msg_svc, conversation):
    sent = await msg_svc.send(conversation.id, MessageSend(content={"text": "auto"}, automated=True))
    assert sent.sender_type == MessageSenderType.AI.value


async def test_send_ai_blocked_during_human_takeover(db, msg_svc, conv_svc, conversation):
    await conv_svc.human_takeover(conversation.id, actor_id="owner")
    with pytest.raises(ForbiddenError):
        await msg_svc.send(conversation.id, MessageSend(content={"text": "x"}, automated=True))


async def test_send_blocked_when_paused(db, msg_svc, conv_svc, conversation):
    await conv_svc.set_mode(conversation.id, ConversationMode.PAUSED.value)
    with pytest.raises(ForbiddenError):
        await msg_svc.send(conversation.id, MessageSend(content={"text": "x"}, automated=False))


async def test_send_blocked_when_writes_disabled(db, msg_svc, conversation, account):
    acct_svc = AccountService(db)
    await acct_svc.set_write_enabled(account.id, False)
    with pytest.raises(ForbiddenError):
        await msg_svc.send(conversation.id, MessageSend(content={"text": "x"}, automated=False))


async def test_send_blocked_by_circuit(db, msg_svc, conversation, account):
    acct_svc = AccountService(db)
    await acct_svc.open_circuit(account.id, capability="MESSAGE_SEND", reason="risk", actor_id="owner")
    with pytest.raises(CircuitOpenError):
        await msg_svc.send(conversation.id, MessageSend(content={"text": "x"}, automated=False))


async def test_send_idempotent_by_key(db, msg_svc, conversation):
    a = await msg_svc.send(conversation.id, MessageSend(content={"text": "x"}, idempotency_key="k1"))
    b = await msg_svc.send(conversation.id, MessageSend(content={"text": "y"}, idempotency_key="k1"))
    assert a.id == b.id
    assert b.content_jsonb["text"] == "x"


# === Reads ===

async def test_mark_read_and_search(db, msg_svc, conversation):
    await _ingest(msg_svc, conversation.id, text="where is my order", platform_message_id="m1")
    await _ingest(msg_svc, conversation.id, text="thanks", platform_message_id="m2")
    hits = await msg_svc.search(conversation.id, "order")
    assert len(hits) == 1
    assert "order" in hits[0].content_jsonb["text"]
    m = await msg_svc.get(hits[0].id)
    read = await msg_svc.mark_read(m.id)
    assert read.status == "READ"


async def test_not_found(db, msg_svc, conv_svc):
    with pytest.raises(NotFoundError):
        await msg_svc.ingest("missing", MessageIngest(content={"text": "x"}))
    # get() follows the other services' convention: returns None for unknown ids
    assert await conv_svc.get("missing") is None
