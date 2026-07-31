"""Unit tests for EventService (spec §9.3, §11.5).

Run with: pytest tests/test_event_service.py
Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401  (register models on Base.metadata)
from app.adapters.base import AdapterResult
from app.core.base import Base
from app.core.constants import EventStatus
from app.core.result import NotFoundError, ValidationError
from app.core.state_machine import InvalidTransitionError
from app.services.event_service import EventService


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
async def svc(db) -> EventService:
    return EventService(db)


def _evt(event_type="MESSAGE", platform_event_id=None, **extra):
    data = {"event_type": event_type, **extra}
    if platform_event_id is not None:
        data["platform_event_id"] = platform_event_id
    return AdapterResult.success("goofish", "acct_ref_1", data=data, raw_ref="raw_1")


async def test_ingest_persists_and_transitions(db, svc):
    ev = await svc.ingest(_evt(content="hello"), "acc_1")
    assert ev.id
    assert ev.status == EventStatus.PERSISTED.value
    assert ev.event_type == "MESSAGE"
    assert ev.payload_hash
    # Raw payload is retained intact (event-first).
    assert ev.payload_jsonb["content"] == "hello"


async def test_ingest_dedup_by_platform_event_id(db, svc):
    first = await svc.ingest(_evt(platform_event_id="e1", content="hello"), "acc_1")
    second = await svc.ingest(_evt(platform_event_id="e1", content="changed"), "acc_1")
    # Same natural key -> same row, no duplicate created.
    assert first.id == second.id
    assert second.payload_jsonb["content"] == "hello"  # original retained, not overwritten
    all_rows = await svc.list_for_account("acc_1")
    assert len(all_rows) == 1


async def test_ingest_dedup_fallback_by_hash_and_bucket(db, svc):
    first = await svc.ingest(_evt(content="same payload"), "acc_1")  # no platform_event_id
    second = await svc.ingest(_evt(content="same payload"), "acc_1")
    assert first.id == second.id
    all_rows = await svc.list_for_account("acc_1")
    assert len(all_rows) == 1


async def test_ingest_keeps_distinct_payloads(db, svc):
    a = await svc.ingest(_evt(content="one"), "acc_1")
    b = await svc.ingest(_evt(content="two"), "acc_1")
    assert a.id != b.id
    assert len(await svc.list_for_account("acc_1")) == 2


async def test_ingest_rejects_invalid_input(db, svc):
    with pytest.raises(ValidationError):
        await svc.ingest("not a valid adapter output", "acc_1")


async def test_parse_binds_and_transitions(db, svc):
    ev = await svc.ingest(_evt(platform_event_id="e2"), "acc_1")
    parsed = await svc.mark_parsed(ev.id, conversation_id="c1", item_id="i1", order_id="o1",
                                   parser_version="v1")
    assert parsed.status == EventStatus.PARSED.value
    assert parsed.conversation_id == "c1"
    assert parsed.item_id == "i1"
    assert parsed.order_id == "o1"
    assert parsed.parser_version == "v1"


async def test_full_process_flow(db, svc):
    ev = await svc.ingest(_evt(platform_event_id="e3"), "acc_1")
    await svc.mark_parsed(ev.id)
    await svc.mark_dispatched(ev.id)
    processed = await svc.mark_processed(ev.id)
    assert processed.status == EventStatus.PROCESSED.value
    assert processed.processed_at is not None
    # Invalid jump PERSISTED -> PROCESSED is rejected.
    fresh = await svc.ingest(_evt(platform_event_id="e4"), "acc_1")
    with pytest.raises(InvalidTransitionError):
        await svc.mark_processed(fresh.id)


async def test_failed_then_dead_letter(db, svc):
    ev = await svc.ingest(_evt(platform_event_id="e5"), "acc_1")
    failed = await svc.mark_failed(ev.id, reason="parse error")
    assert failed.status == EventStatus.FAILED.value
    assert failed.retry_count == 1
    dead = await svc.mark_dead_letter(failed.id, reason="max retries")
    assert dead.status == EventStatus.DEAD_LETTER.value


async def test_failed_retry_reenters_pipeline(db, svc):
    ev = await svc.ingest(_evt(platform_event_id="e6"), "acc_1")
    failed = await svc.mark_failed(ev.id)
    retried = await svc.mark_failed(failed.id, retry=True)
    assert retried.status == EventStatus.PERSISTED.value
    assert retried.retry_count == 1  # retry does not increment


async def test_get_and_list_for_account(db, svc):
    await svc.ingest(_evt(platform_event_id="e7"), "acc_1")
    await svc.ingest(_evt(platform_event_id="e8"), "acc_2")
    assert await svc.get("nope") is None
    acc1 = await svc.list_for_account("acc_1")
    assert len(acc1) == 1
    # Filter by status.
    persisted = await svc.list_for_account("acc_1", status=EventStatus.PERSISTED.value)
    assert len(persisted) == 1
