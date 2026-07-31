"""Tests for P5: reconciliation, alerting, fault injection (spec §9.11, §17.3, §18.7)."""

import os
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.core.base import Base, gen_ulid
from app.core.constants import (
    AlertChannelKind,
    CircuitScope,
    CircuitState,
    FaultType,
    IncidentSeverity,
    OrderState,
    ReconciliationExceptionType,
)
from app.core.result import FaultInjectedError, NotFoundError
from app.db import get_db
from app.main import app
from app.models.account import XianyuAccount
from app.models.circuit import CircuitBreaker
from app.models.incident import Incident
from app.models.order import Order
from app.services.alert_service import AlertService, LogAlertChannel, WebhookAlertChannel
from app.services.fault_service import FaultService
from app.services.reconciliation_service import ReconciliationService


# =====================================================================
# fixtures
# =====================================================================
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
async def client():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    eng_ddl = create_async_engine(f"sqlite+aiosqlite:///{path}")
    async with eng_ddl.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await eng_ddl.dispose()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", future=True)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override():
        async with maker() as s:
            try:
                yield s
                await s.commit()
            except Exception:
                await s.rollback()
                raise

    app.dependency_overrides[get_db] = override
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c, maker
    app.dependency_overrides.clear()
    await engine.dispose()
    os.remove(path)


# --- helpers ---------------------------------------------------------
async def _account(session: AsyncSession, name: str = "acct-1") -> XianyuAccount:
    acct = XianyuAccount(id=gen_ulid(), name=name, adapter_type="mock")
    session.add(acct)
    await session.flush()
    return acct


async def _order(
    session: AsyncSession,
    account_id: str,
    *,
    state: str,
    platform_order_id: str = "P-1",
    platform_state: str | None = None,
) -> Order:
    o = Order(
        id=gen_ulid(),
        account_id=account_id,
        platform_order_id=platform_order_id,
        state=state,
        platform_state=platform_state,
    )
    session.add(o)
    await session.flush()
    return o


# =====================================================================
# Reconciliation (§9.11)
# =====================================================================
async def test_reconcile_clean_snapshot_has_no_exception(db):
    acct = await _account(db)
    await _order(db, acct.id, state=OrderState.PAID.value, platform_order_id="P-1")
    rows = await ReconciliationService(db).reconcile_orders(
        acct.id, [{"platform_order_id": "P-1", "state": "PAID"}]
    )
    assert rows == []


async def test_reconcile_fulfilled_without_paid_is_p0_and_trips_breaker(db):
    """The highest-priority divergence: local FULFILLED but platform not paid."""
    acct = await _account(db)
    await _order(db, acct.id, state=OrderState.FULFILLED.value, platform_order_id="P-9")

    rows = await ReconciliationService(db).reconcile_orders(
        acct.id, [{"platform_order_id": "P-9", "state": "WAIT_BUYER_PAY"}]
    )
    assert len(rows) == 1
    assert rows[0].exception_type == ReconciliationExceptionType.FULFILLED_WITHOUT_PAID.value

    # P0 incident raised
    inc = (await db.execute(select(Incident))).scalars().all()
    assert len(inc) == 1
    assert inc[0].severity == IncidentSeverity.P0.value
    assert inc[0].type == "FULFILLED_WITHOUT_PAID"

    # global fulfillment circuit tripped
    cb = (
        await db.execute(
            select(CircuitBreaker).where(CircuitBreaker.capability == "FULFILLMENT")
        )
    ).scalar_one()
    assert cb.scope_type == CircuitScope.GLOBAL.value
    assert cb.state == CircuitState.OPEN.value

    # an alert left the platform
    alerts = await AlertService(db).list()
    assert alerts and alerts[0].severity == IncidentSeverity.P0.value


async def test_reconcile_paid_not_fulfilled(db):
    acct = await _account(db)
    await _order(db, acct.id, state=OrderState.PAID.value, platform_order_id="P-2")
    rows = await ReconciliationService(db).reconcile_orders(
        acct.id, [{"platform_order_id": "P-2", "state": "WAIT_BUYER_PAY"}]
    )
    assert len(rows) == 1
    assert rows[0].exception_type == ReconciliationExceptionType.PAID_NOT_FULFILLED.value
    # not escalated to P0
    assert (await db.execute(select(Incident))).scalars().all() == []


async def test_reconcile_status_mismatch_when_platform_ahead(db):
    acct = await _account(db)
    await _order(db, acct.id, state=OrderState.PAID.value, platform_order_id="P-3")
    rows = await ReconciliationService(db).reconcile_orders(
        acct.id, [{"platform_order_id": "P-3", "state": "DELIVERED"}]
    )
    assert len(rows) == 1
    assert rows[0].exception_type == ReconciliationExceptionType.STATUS_MISMATCH.value


async def test_reconcile_platform_order_missing_locally(db):
    acct = await _account(db)
    rows = await ReconciliationService(db).reconcile_orders(
        acct.id, [{"platform_order_id": "P-ghost", "state": "PAID"}]
    )
    assert len(rows) == 1
    assert rows[0].exception_type == ReconciliationExceptionType.PLATFORM_ORDER_MISSING_LOCALLY.value
    assert rows[0].entity_id == "P-ghost"


async def test_reconcile_local_order_missing_on_platform(db):
    acct = await _account(db)
    o = await _order(db, acct.id, state=OrderState.PAID.value, platform_order_id="P-lonely")
    rows = await ReconciliationService(db).reconcile_orders(acct.id, [])
    assert len(rows) == 1
    assert rows[0].exception_type == ReconciliationExceptionType.LOCAL_ORDER_MISSING_ON_PLATFORM.value
    assert rows[0].entity_id == o.id


async def test_reconcile_order_uses_last_synced_platform_state(db):
    acct = await _account(db)
    o = await _order(
        db,
        acct.id,
        state=OrderState.FULFILLED.value,
        platform_order_id="P-4",
        platform_state="WAIT_BUYER_PAY",
    )
    exc = await ReconciliationService(db).reconcile_order(o.id)
    assert exc is not None
    assert exc.exception_type == ReconciliationExceptionType.FULFILLED_WITHOUT_PAID.value


async def test_reconcile_order_not_found(db):
    with pytest.raises(NotFoundError):
        await ReconciliationService(db).reconcile_order("nope")


async def test_list_and_resolve_exceptions(db):
    acct = await _account(db)
    await _order(db, acct.id, state=OrderState.PAID.value, platform_order_id="P-5")
    rows = await ReconciliationService(db).reconcile_orders(
        acct.id, [{"platform_order_id": "P-5", "state": "WAIT_BUYER_PAY"}]
    )
    svc = ReconciliationService(db)
    assert len(await svc.list_exceptions(account_id=acct.id, resolved=False)) == 1

    resolved = await svc.resolve(rows[0].id, note="manually refunded")
    assert resolved.resolved is True
    assert resolved.resolved_at is not None
    assert "manually refunded" in resolved.detail
    assert await svc.list_exceptions(account_id=acct.id, resolved=False) == []


# =====================================================================
# Alerting (§17.3)
# =====================================================================
async def test_alert_dispatch_records_channel(db):
    rows = await AlertService(db).dispatch("P2", "标题", "正文")
    assert len(rows) == 1
    assert rows[0].channel == AlertChannelKind.LOG.value
    assert rows[0].status == "SENT"
    assert rows[0].sent_at is not None


async def test_p0_alert_forced_off_platform(db):
    """P0/P1 must leave Xianyu: an off-platform channel is appended if missing."""
    svc = AlertService(db, channels={"XIANYU_INAPP": LogAlertChannel()})
    svc.channels["XIANYU_INAPP"].kind = "XIANYU_INAPP"
    rows = await svc.dispatch("P0", "严重告警", "body", channels=["XIANYU_INAPP"])
    kinds = {r.channel for r in rows}
    # LOG is appended because the requested channel is not off-platform
    assert AlertChannelKind.LOG.value in kinds


async def test_p3_alert_not_forced_off_platform(db):
    svc = AlertService(db, channels={"XIANYU_INAPP": LogAlertChannel()})
    rows = await svc.dispatch("P3", "普通告警", "body", channels=["XIANYU_INAPP"])
    assert {r.channel for r in rows} == {"XIANYU_INAPP"}


async def test_alert_channel_failure_recorded_not_raised(db):
    class BoomChannel:
        kind = "WECHAT"

        async def send(self, severity, title, body, target):
            raise RuntimeError("webhook down")

    svc = AlertService(db, channels={"WECHAT": BoomChannel()})
    rows = await svc.dispatch("P1", "t", "b", channels=["WECHAT"])
    failed = [r for r in rows if r.channel == "WECHAT"][0]
    assert failed.status == "FAILED"
    assert "webhook down" in failed.error
    # P1 must not be silently lost: the LOG fallback still delivers it
    fallback = [r for r in rows if r.channel == AlertChannelKind.LOG.value]
    assert fallback and fallback[0].status == "SENT"


async def test_webhook_channel_posts_payload(db):
    sent: list[tuple] = []

    async def fake_post(url, payload):
        sent.append((url, payload))

    ch = WebhookAlertChannel("https://hook.example/x", kind=AlertChannelKind.DINGTALK.value, post=fake_post)
    svc = AlertService(db, channels={ch.kind: ch})
    rows = await svc.dispatch("P1", "钉钉告警", "内容", channels=[ch.kind])
    assert rows[0].status == "SENT"
    assert sent and sent[0][0] == "https://hook.example/x"
    assert sent[0][1]["title"] == "钉钉告警"


async def test_alert_list_filters(db):
    svc = AlertService(db)
    await svc.dispatch("P0", "a", "b")
    await svc.dispatch("P3", "c", "d")
    assert len(await svc.list(severity="P0")) == 1
    assert len(await svc.list(status="SENT")) == 2


# =====================================================================
# Fault injection (§18.7)
# =====================================================================
async def test_inject_and_detect_fault(db):
    svc = FaultService(db)
    await svc.inject(FaultType.LLM_TIMEOUT.value)
    assert await svc.is_active(FaultType.LLM_TIMEOUT.value) is True
    assert await svc.is_active(FaultType.KILL_ADAPTER.value) is False


async def test_assert_not_active_raises(db):
    svc = FaultService(db)
    await svc.inject(FaultType.DB_UNAVAILABLE.value)
    with pytest.raises(FaultInjectedError) as ei:
        await svc.assert_not_active(FaultType.DB_UNAVAILABLE.value)
    assert ei.value.status_code == 503
    assert ei.value.code == "FAULT_INJECTED"
    # a different fault type passes through
    await svc.assert_not_active(FaultType.CLOCK_SKEW.value)


async def test_fault_scoped_to_account(db):
    svc = FaultService(db)
    await svc.inject(FaultType.KILL_ADAPTER.value, scope="ACCOUNT", account_id="acct-a")
    assert await svc.is_active(FaultType.KILL_ADAPTER.value, account_id="acct-a") is True
    assert await svc.is_active(FaultType.KILL_ADAPTER.value, account_id="acct-b") is False


async def test_fault_target_filter(db):
    svc = FaultService(db)
    await svc.inject(FaultType.KILL_WORKER.value, target="outbox-worker")
    assert await svc.is_active(FaultType.KILL_WORKER.value, target="outbox-worker") is True
    assert await svc.is_active(FaultType.KILL_WORKER.value, target="event-worker") is False


async def test_revoke_fault(db):
    svc = FaultService(db)
    f = await svc.inject(FaultType.NETWORK_HIGH_LATENCY.value)
    await svc.revoke(f.id)
    assert await svc.is_active(FaultType.NETWORK_HIGH_LATENCY.value) is False
    assert f.revoked_at is not None


async def test_fault_auto_expires(db):
    svc = FaultService(db)
    await svc.inject(FaultType.SHADOW_DIVERGENCE.value, ttl_seconds=1)
    future = datetime.now(timezone.utc) + timedelta(seconds=5)
    assert await svc.is_active(FaultType.SHADOW_DIVERGENCE.value, now=future) is False
    n = await svc.expire_due(now=future)
    assert n == 1
    assert await svc.list(active_only=True) == []


async def test_revoke_unknown_fault(db):
    with pytest.raises(NotFoundError):
        await FaultService(db).revoke("missing")


# =====================================================================
# API wiring (§12.4, §17.3, §18.7)
# =====================================================================
async def test_api_reconciliation_run_and_list(client):
    c, maker = client
    async with maker() as s:
        acct = await _account(s)
        await _order(s, acct.id, state=OrderState.FULFILLED.value, platform_order_id="P-API")
        await s.commit()
        aid = acct.id

    r = await c.post(
        "/api/v1/reconciliation/run",
        json={"account_id": aid, "platform_orders": [{"platform_order_id": "P-API", "state": "WAIT_BUYER_PAY"}]},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["meta"]["exception_count"] == 1
    assert body["data"][0]["exception_type"] == "FULFILLED_WITHOUT_PAID"

    r2 = await c.get(f"/api/v1/reconciliation/exceptions?account_id={aid}")
    assert r2.status_code == 200
    assert len(r2.json()["data"]) == 1

    exc_id = body["data"][0]["id"]
    r3 = await c.post(f"/api/v1/reconciliation/exceptions/{exc_id}/resolve?note=done")
    assert r3.status_code == 200
    assert r3.json()["data"]["resolved"] is True


async def test_api_manual_reconcile(client):
    c, maker = client
    async with maker() as s:
        acct = await _account(s)
        o = await _order(
            s,
            acct.id,
            state=OrderState.FULFILLED.value,
            platform_order_id="P-M",
            platform_state="PAID",
        )
        await s.commit()
        oid = o.id

    # explicit override: platform says not paid -> divergence
    r = await c.post(f"/api/v1/orders/{oid}/manual-reconcile?platform_state=WAIT_BUYER_PAY")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["diverged"] is True
    assert body["data"]["exception"]["exception_type"] == "FULFILLED_WITHOUT_PAID"


async def test_api_alerts(client):
    c, _ = client
    r = await c.post("/api/v1/alerts/test", json={"severity": "P1", "title": "测试告警", "body": "hi"})
    assert r.status_code == 200, r.text
    assert r.json()["data"][0]["severity"] == "P1"

    r2 = await c.get("/api/v1/alerts?severity=P1")
    assert r2.status_code == 200
    assert len(r2.json()["data"]) >= 1


async def test_api_faults(client):
    c, _ = client
    r = await c.post("/api/v1/faults", json={"fault_type": "LLM_TIMEOUT", "ttl_seconds": 60})
    assert r.status_code == 200, r.text
    fid = r.json()["data"]["id"]

    r2 = await c.get("/api/v1/faults")
    assert any(f["id"] == fid for f in r2.json()["data"])

    r3 = await c.post(f"/api/v1/faults/{fid}/revoke")
    assert r3.status_code == 200
    assert r3.json()["data"]["active"] is False

    r4 = await c.get("/api/v1/faults?active_only=true")
    assert all(f["id"] != fid for f in r4.json()["data"])
