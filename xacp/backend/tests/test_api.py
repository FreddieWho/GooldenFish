"""API-layer integration tests (spec §12) via ASGI transport + temp-file DB.

Covers the core resource groups end-to-end without a real Postgres.
Orders/incidents are created internally by the platform (no POST endpoint in §12),
so they are seeded through the service layer against the same engine.
"""

import os
import tempfile

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from app import models  # noqa: F401
from app.core.base import Base
from app.main import app
from app.db import get_db
from app.services.account_service import AccountService
from app.services.order_service import OrderService
from app.services.incident_service import IncidentService
from app.schemas.order import OrderCreate


@pytest_asyncio.fixture
async def client():
    # Temp file DB: each connection opens the file (separate greenlet contexts),
    # avoiding the in-memory StaticPool greenlet conflicts. Data persists via commit.
    # A throwaway engine runs the DDL (run_sync) and is disposed, so the test engine
    # starts with a clean greenlet context (a single engine doing run_sync then
    # async writes triggers sqlalchemy MissingGreenlet).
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


async def _make_account(c, maker, name="a1", write_enabled=True):
    r = await c.post("/api/v1/accounts", json={"name": name, "adapter_type": "goofish"})
    acc_id = r.json()["data"]["id"]
    if write_enabled:
        async with maker() as s:
            await AccountService(s).set_write_enabled(acc_id, True)
            await s.commit()
    return acc_id


async def test_health(client):
    c, _ = client
    r = await c.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


async def test_accounts_crud(client):
    c, maker = client
    r = await c.post("/api/v1/accounts", json={"name": "a1", "adapter_type": "goofish"})
    assert r.status_code == 200 and r.json()["success"] is True
    acc_id = r.json()["data"]["id"]
    r = await c.get("/api/v1/accounts")
    assert r.status_code == 200 and len(r.json()["data"]) == 1
    r = await c.get(f"/api/v1/accounts/{acc_id}")
    assert r.status_code == 200 and r.json()["data"]["id"] == acc_id
    r = await c.get("/api/v1/accounts/missing")
    assert r.status_code == 200 and r.json()["success"] is False


async def test_account_circuit_control(client):
    c, maker = client
    acc_id = await _make_account(c, maker)
    r = await c.post(f"/api/v1/accounts/{acc_id}/circuit/open", json={"reason": "test"})
    assert r.status_code == 200 and r.json()["data"]["state"] == "OPEN"
    r = await c.post(f"/api/v1/accounts/{acc_id}/circuit/close")
    assert r.json()["data"]["state"] == "CLOSED"


async def test_items_flow(client):
    c, maker = client
    acc_id = await _make_account(c, maker)
    r = await c.post("/api/v1/items/drafts", params={"account_id": acc_id}, json={"title": "x", "price": 10})
    assert r.status_code == 200 and r.json()["success"] is True
    item_id = r.json()["data"]["id"]
    r = await c.get(f"/api/v1/items/{item_id}")
    assert r.status_code == 200 and r.json()["data"]["id"] == item_id
    r = await c.post(f"/api/v1/items/{item_id}/dry-run")
    assert r.status_code == 200


async def test_conversation_and_message(client):
    c, maker = client
    acc_id = await _make_account(c, maker)
    r = await c.post("/api/v1/conversations", params={"account_id": acc_id}, json={"platform_conversation_id": "pc1"})
    assert r.status_code == 200 and r.json()["success"] is True
    conv_id = r.json()["data"]["id"]
    r = await c.post(f"/api/v1/conversations/{conv_id}/messages", json={"content": {"text": "hi"}, "direction": "OUTBOUND"})
    assert r.status_code == 200
    r = await c.get(f"/api/v1/conversations/{conv_id}/messages")
    assert r.status_code == 200 and len(r.json()["data"]) >= 1
    r = await c.post(f"/api/v1/conversations/{conv_id}/takeover")
    assert r.status_code == 200 and r.json()["data"]["mode"] == "HUMAN_ACTIVE"


async def test_orders_flow(client):
    c, maker = client
    acc_id = await _make_account(c, maker)
    async with maker() as s:
        o = await OrderService(s).create(acc_id, OrderCreate(platform_order_id="po1"))
        await s.commit()
        order_id = o.id
    r = await c.get(f"/api/v1/orders/{order_id}")
    assert r.status_code == 200 and r.json()["data"]["id"] == order_id
    r = await c.get("/api/v1/orders", params={"account_id": acc_id})
    assert len(r.json()["data"]) == 1
    r = await c.get(f"/api/v1/orders/{order_id}/history")
    assert r.status_code == 200
    r = await c.post(f"/api/v1/orders/{order_id}/sync")
    assert r.status_code == 200


async def test_policies_flow(client):
    c, maker = client
    acc_id = await _make_account(c, maker)
    r = await c.post("/api/v1/policies", json={"account_id": acc_id, "policy": {"reply": {"min_confidence": 0.8}}})
    assert r.status_code == 200
    pid = r.json()["data"]["id"]
    r = await c.post(f"/api/v1/policies/{pid}/validate")
    assert r.status_code == 200 and r.json()["data"]["ok"] is True
    r = await c.post(f"/api/v1/policies/{pid}/publish")
    assert r.status_code == 200 and r.json()["data"]["status"] == "PUBLISHED"


async def test_incidents_flow(client):
    c, maker = client
    acc_id = await _make_account(c, maker)
    async with maker() as s:
        inc = await IncidentService(s).create("P1", "ORDER_CONFLICT", "x", account_id=acc_id)
        await s.commit()
        iid = inc.id
    r = await c.get(f"/api/v1/incidents/{iid}")
    assert r.status_code == 200 and r.json()["data"]["id"] == iid
    r = await c.post(f"/api/v1/incidents/{iid}/acknowledge")
    assert r.status_code == 200 and r.json()["data"]["status"] == "ACKNOWLEDGED"
    r = await c.get("/api/v1/incidents", params={"severity": "P1"})
    assert len(r.json()["data"]) == 1


async def test_adapters_and_audit(client):
    c, maker = client
    r = await c.get("/api/v1/adapters")
    assert r.status_code == 200 and "goofish" in r.json()["data"]
    r = await c.get("/api/v1/audit")
    assert r.status_code == 200 and r.json()["success"] is True
    r = await c.get("/api/v1/metrics/summary")
    assert r.status_code == 200


# --- Agent Operations Plane (§12.10, §12.11, §19) ---


async def test_agent_run_lifecycle_api(client):
    c, maker = client
    r = await c.post("/api/v1/agent-runs", json={"task_type": "install", "requested_by": "owner"})
    assert r.status_code == 200 and r.json()["success"] is True
    run_id = r.json()["data"]["id"]
    assert r.json()["data"]["network_policy_jsonb"]["default"] == "DENY"

    for step in ("plan", "provision", "start"):
        assert (await c.post(f"/api/v1/agent-runs/{run_id}/{step}")).status_code == 200

    r = await c.post(f"/api/v1/agent-runs/{run_id}/steps", json={"step_type": "TEST"})
    assert r.status_code == 200 and r.json()["data"]["sequence_no"] == 1
    r = await c.get(f"/api/v1/agent-runs/{run_id}/steps")
    assert len(r.json()["data"]) == 1

    r = await c.post(f"/api/v1/agent-runs/{run_id}/request-validation")
    assert r.json()["data"]["state"] == "VALIDATING"
    # validator rejects: unfinished step + no evidence bundle
    r = await c.post(f"/api/v1/agent-runs/{run_id}/validate")
    assert r.json()["data"]["passed"] is False
    assert "evidence_bundle_attached" in r.json()["data"]["failures"]
    assert (await c.get(f"/api/v1/agent-runs/{run_id}")).json()["data"]["state"] == "VALIDATING"


async def test_tool_registry_and_gate_api(client):
    c, maker = client
    r = await c.post(
        "/api/v1/tools",
        json={"tool_id": "local.read_log", "provider": "agent-runner", "risk_class": "R0"},
    )
    assert r.status_code == 200
    r = await c.get("/api/v1/tools")
    assert len(r.json()["data"]) == 1
    r = await c.post(
        "/api/v1/tools/local.read_log/dry-run", params={"autonomy_level": "L3"}, json={}
    )
    assert r.json()["data"]["decision"] == "AUTO"
    # unregistered tool must be refused
    r = await c.post("/api/v1/tools/nope/invoke", json={"tool_id": "nope", "input": {}})
    assert r.status_code == 403 and r.json()["success"] is False


async def test_approval_flow_api(client):
    c, maker = client
    r = await c.post(
        "/api/v1/approvals",
        json={"request_type": "tool_invocation", "risk_class": "R4", "requested_by": "ai"},
    )
    aid = r.json()["data"]["id"]
    # R4 needs strong auth
    r = await c.post(f"/api/v1/approvals/{aid}/approve", json={"actor_id": "owner"})
    assert r.status_code == 403
    r = await c.post(
        f"/api/v1/approvals/{aid}/approve",
        json={"actor_id": "owner", "strong_auth_verified": True},
    )
    assert r.json()["data"]["status"] == "APPROVED"
    r = await c.get("/api/v1/approvals", params={"status": "APPROVED"})
    assert len(r.json()["data"]) == 1


async def test_gate0_report_api(client):
    c, maker = client
    r = await c.get("/api/v1/gates/gate0")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["gate"] == "GATE_0"
    # no tools registered yet -> gate fails, and the reason is explicit
    assert "tool_registry_populated" in data["failed_checks"]
