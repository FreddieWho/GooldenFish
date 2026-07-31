"""Unit tests for ItemService (spec §9.4, §11.8, §11.9, §12.2).

Run with: pytest tests/test_item_service.py
Uses an in-memory async SQLite DB (aiosqlite) — no Postgres required.
"""

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401  (register models on Base.metadata)
from app.core.base import Base
from app.core.constants import ItemStatus
from app.core.result import (
    CircuitOpenError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)
from app.schemas.account import AccountCreate
from app.schemas.item import ItemCreate, ItemUpdate
from app.services.account_service import AccountService
from app.services.item_service import ItemService
from app.models.item import ItemOperation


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
async def svc(db, account):
    # High limits so normal tests are not throttled; rate-limit is tested explicitly.
    return ItemService(db, per_minute_limit=100, per_day_limit=1000)


async def _draft(svc, account, is_test_item=True, price=10.0, title="Test Item", description=None):
    data = ItemCreate(title=title, price=price, description=description, is_test_item=is_test_item)
    return await svc.create_draft(account.id, data, is_test_item=is_test_item)


async def test_create_draft_is_test_item(db, svc, account):
    item = await _draft(svc, account)
    assert item.status == ItemStatus.DRAFT.value
    assert item.is_test_item is True
    assert item.account_id == account.id


async def test_publish_test_item_succeeds(db, svc, account):
    item = await _draft(svc, account)
    published = await svc.publish(item.id)
    assert published.status == ItemStatus.PUBLISHED.value
    assert published.platform_item_id


async def test_list_for_account_filters_test(db, svc, account):
    await _draft(svc, account, is_test_item=True)
    await _draft(svc, account, is_test_item=False)
    all_items = await svc.list_for_account(account.id)
    assert len(all_items) == 2
    non_test = await svc.list_for_account(account.id, include_test=False)
    assert len(non_test) == 1
    assert non_test[0].is_test_item is False


async def test_publish_non_test_requires_approval(db, svc, account):
    item = await _draft(svc, account, is_test_item=False)
    with pytest.raises(ForbiddenError):
        await svc.publish(item.id)  # no human approval
    approved = await svc.publish(item.id, approved=True)
    assert approved.status == ItemStatus.PUBLISHED.value


async def test_publish_automated_requires_test_item(db, svc, account):
    item = await _draft(svc, account, is_test_item=False)
    with pytest.raises(ForbiddenError):
        await svc.publish(item.id, automated=True, approved=True)


async def test_publish_blocked_when_writes_disabled(db, account):
    svc = ItemService(db, per_minute_limit=100, per_day_limit=1000)
    # disable writes on the account
    acct_svc = AccountService(db)
    await acct_svc.set_write_enabled(account.id, False)
    item = await _draft(svc, account)
    with pytest.raises(ForbiddenError):
        await svc.publish(item.id)


async def test_publish_blocked_by_circuit(db, svc, account):
    acct_svc = AccountService(db)
    await acct_svc.open_circuit(account.id, capability="ITEM_PUBLISH", reason="risk", actor_id="owner")
    item = await _draft(svc, account)
    with pytest.raises(CircuitOpenError):
        await svc.publish(item.id)
    # force bypasses the circuit
    forced = await svc.publish(item.id, force=True)
    assert forced.status == ItemStatus.PUBLISHED.value


async def test_risk_scan_blocks_invalid(db, svc, account):
    item = await _draft(svc, account)
    item.price = 0  # invalidate after creation
    await db.flush()
    blocked = await svc.publish(item.id)
    assert blocked.status == ItemStatus.RISK_BLOCKED.value
    op_res = await db.execute(
        select(ItemOperation).where(ItemOperation.item_id == item.id, ItemOperation.status == "FAILED")
    )
    assert op_res.scalar_one_or_none() is not None


async def test_dry_run_no_state_change(db, svc, account):
    item = await _draft(svc, account)
    result = await svc.publish(item.id, dry_run=True)
    assert result["dry_run"] is True
    assert result["risk"]["passed"] is True
    assert result["would_publish"] is True
    # item must remain DRAFT
    assert (await svc.get(item.id)).status == ItemStatus.DRAFT.value


async def test_publish_is_idempotent(db, svc, account):
    item = await _draft(svc, account)
    first = await svc.publish(item.id)
    second = await svc.publish(item.id)
    assert first.id == second.id
    assert second.status == ItemStatus.PUBLISHED.value
    ops = await db.execute(
        select(ItemOperation).where(ItemOperation.item_id == item.id, ItemOperation.status == "SUCCEEDED")
    )
    assert len(ops.scalars().all()) == 1


async def test_update_published_item(db, svc, account):
    item = await _draft(svc, account)
    await svc.publish(item.id)
    updated = await svc.update(item.id, ItemUpdate(title="New Title", price=12.5))
    assert updated.status == ItemStatus.PUBLISHED.value
    assert updated.title == "New Title"
    assert updated.price == 12.5


async def test_unpublish_flow(db, svc, account):
    item = await _draft(svc, account)
    await svc.publish(item.id)
    unpublished = await svc.unpublish(item.id)
    assert unpublished.status == ItemStatus.UNPUBLISHED.value


async def test_unpublish_only_when_published(db, svc, account):
    item = await _draft(svc, account)
    with pytest.raises(ValidationError):
        await svc.unpublish(item.id)  # still DRAFT


async def test_rate_limit_per_minute(db, account):
    svc = ItemService(db, per_minute_limit=1, per_day_limit=100)
    a = await _draft(svc, account, is_test_item=True)
    await svc.publish(a.id)  # consumes the single per-minute slot
    b = await _draft(svc, account, is_test_item=True)
    with pytest.raises(RateLimitError):
        await svc.publish(b.id)


async def test_sync_status_reconciles(db, svc, account):
    item = await _draft(svc, account)
    await svc.publish(item.id)
    synced = await svc.sync_status(item.id, platform_status="off_shelf",
                                   platform_item_id="plat_123", snapshot={"foo": "bar"})
    assert synced.status == ItemStatus.UNPUBLISHED.value
    assert synced.platform_item_id == "plat_123"
    assert synced.raw_snapshot_jsonb == {"foo": "bar"}
    assert synced.last_synced_at is not None
