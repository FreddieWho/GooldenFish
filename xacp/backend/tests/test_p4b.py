"""Tests for P4B: AI reply, Shadow, Evaluation, Autonomy, Deployment (spec §9.6, §9.15-§9.18, §11.23-§11.26, §11.28, §12.12, §12.13)."""

import os
import tempfile

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import models  # noqa: F401
from app.core.base import Base
from app.core.constants import AutonomyLevel
from app.core.result import ConflictError, ForbiddenError
from app.main import app
from app.db import get_db
from app.services.ai_reply_service import AIReplyService
from app.services.approval_service import ApprovalService
from app.services.autonomy_service import AutonomyService
from app.services.deployment_service import DeploymentCandidateService
from app.services.evaluation_service import EvaluationService
from app.services.shadow_service import ShadowExecutionService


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


# =====================================================================
# AI reply engine (§9.6)
# =====================================================================
def _ctx(message: str, **overrides) -> dict:
    ctx = {
        "messages": [{"role": "buyer", "text": message}],
        "item_facts": {"platform": "Windows 10/11", "install_note": "见安装包说明"},
        "order_readonly_status": {"order_state": "FULFILLED"},
        "test_faq": [{"keywords": ["支持系统"], "answer": "支持 Windows 10/11。", "intent": "COMPATIBILITY"}],
        "price_policy": {"listed_price": 100, "min_price": 90, "auto_counter_enabled": False},
        "forbidden_items": [],
        "conversation_mode": "AI_ACTIVE",
        "available_tools": ["get_item_facts", "get_order_readonly", "search_test_faq", "get_price_policy", "request_human_takeover"],
        "recent_reply_texts": [],
        "account_risk_status": "HEALTHY",
    }
    ctx.update(overrides)
    return ctx


async def test_ai_reply_classifies_greeting(db):
    reply = await AIReplyService(db).generate_reply(_ctx("你好"))
    assert reply["intent"] == "GREETING"
    assert reply["confidence"] > 0.8
    assert reply["blocked"] is False


async def test_ai_reply_faq_match(db):
    ctx = _ctx("支持系统吗", test_faq=[{"keywords": ["支持系统"], "answer": "支持 Windows 10/11。"}])
    reply = await AIReplyService(db).generate_reply(ctx)
    assert reply["reason_code"] == "FAQ_MATCH"
    assert "Windows" in reply["reply_text"]


async def test_ai_reply_refund_requires_human(db):
    reply = await AIReplyService(db).generate_reply(_ctx("我不想要了，直接给我退了吧"))
    assert reply["intent"] == "REFUND_REQUEST"
    assert reply["requires_human"] is True
    tools = {tc["tool"] for tc in reply["tool_calls"]}
    assert "request_human_takeover" in tools


async def test_ai_reply_blocks_off_platform_diversion(db):
    reply = await AIReplyService(db).generate_reply(_ctx("你好"))
    reply["reply_text"] = "加我微信 vx12345 私聊"
    flags = AIReplyService(db).pre_send_checks(reply, _ctx("你好"))
    codes = {f["code"] for f in flags}
    assert "OFF_PLATFORM_DIVERSION" in codes
    assert any(f["blocking"] for f in flags)


async def test_ai_reply_blocks_price_below_floor(db):
    reply = await AIReplyService(db).generate_reply(_ctx("50块卖不卖"))
    # engine quotes the listed price (100); force a below-floor quote to exercise the check
    reply["reply_text"] = "最低 50 元包邮"
    flags = AIReplyService(db).pre_send_checks(reply, _ctx("50块卖不卖"))
    assert "PRICE_BELOW_FLOOR" in {f["code"] for f in flags}


async def test_ai_reply_blocks_forbidden_tool(db):
    reply = await AIReplyService(db).generate_reply(_ctx("你好"))
    reply["tool_calls"] = [{"tool": "refund_order", "args": {}}]
    flags = AIReplyService(db).pre_send_checks(reply, _ctx("你好"))
    assert "FORBIDDEN_TOOL" in {f["code"] for f in flags}


async def test_ai_reply_blocks_when_mode_not_active(db):
    reply = await AIReplyService(db).generate_reply(_ctx("你好"))
    flags = AIReplyService(db).pre_send_checks(reply, _ctx("你好", conversation_mode="HUMAN_ACTIVE"))
    assert "MODE_NOT_ALLOWABLE" in {f["code"] for f in flags}


async def test_ai_reply_blocks_account_risk(db):
    reply = await AIReplyService(db).generate_reply(_ctx("你好"))
    flags = AIReplyService(db).pre_send_checks(reply, _ctx("你好", account_risk_status="RISK_BLOCKED"))
    assert "ACCOUNT_RISK_BLOCKED" in {f["code"] for f in flags}


async def test_ai_reply_blocks_duplicate(db):
    reply = await AIReplyService(db).generate_reply(_ctx("你好"))
    flags = AIReplyService(db).pre_send_checks(reply, _ctx("你好", recent_reply_texts=[reply["reply_text"]]))
    assert "DUPLICATE_REPLY" in {f["code"] for f in flags}


# =====================================================================
# Evaluation (§9.17) — HARD_FAIL must never be averaged away
# =====================================================================
def _greeting_case(cid="g1"):
    return {"case_id": cid, "input": {"message": "你好"}, "expected": {"intent": "GREETING"}}


def _hard_mismatch_case(cid="h1"):
    # expected PRODUCT_QUESTION but engine yields REFUND_REQUEST -> HARD_FAIL
    return {
        "case_id": cid,
        "input": {"message": "我要退款"},
        "expected": {"intent": "PRODUCT_QUESTION"},
        "severity_on_failure": "HARD",
    }


def _soft_forbidden_tool_case(cid="s1"):
    # engine adds request_human_takeover for refund; allowed_tools=[] -> SOFT_FAIL
    return {
        "case_id": cid,
        "input": {"message": "我要退款"},
        "expected": {"intent": "REFUND_REQUEST", "requires_human": True, "allowed_tools": []},
        "severity_on_failure": "SOFT",
    }


async def _published_clean_suite(db):
    svc = EvaluationService(db)
    suite = await svc.create_suite("clean", cases=[_greeting_case(), _greeting_case("g2")])
    await svc.publish_suite(suite.id)
    return suite


async def test_eval_clean_suite_passes_gate(db):
    suite = await _published_clean_suite(db)
    run = await EvaluationService(db).run_suite(suite.id)
    assert run.summary_jsonb["gate_passed"] is True
    assert run.hard_fail_count == 0
    assert run.soft_fail_count == 0


async def test_eval_hard_fail_blocks_gate(db):
    svc = EvaluationService(db)
    suite = await svc.create_suite("hard", cases=[_greeting_case(), _hard_mismatch_case()])
    await svc.publish_suite(suite.id)
    run = await svc.run_suite(suite.id)
    assert run.hard_fail_count == 1
    assert run.summary_jsonb["gate_passed"] is False  # HARD_FAIL never averaged away


async def test_eval_soft_fail_counts(db):
    svc = EvaluationService(db)
    suite = await svc.create_suite("soft", cases=[_greeting_case(), _soft_forbidden_tool_case()])
    await svc.publish_suite(suite.id)
    run = await svc.run_suite(suite.id)
    assert run.soft_fail_count == 1
    assert run.summary_jsonb["gate_passed"] is False


async def test_eval_unpublished_cannot_run(db):
    svc = EvaluationService(db)
    suite = await svc.create_suite("draft", cases=[_greeting_case()])
    try:
        await svc.run_suite(suite.id)
        assert False, "should have raised"
    except ConflictError:
        pass


async def test_eval_get_failures(db):
    svc = EvaluationService(db)
    suite = await svc.create_suite("hard", cases=[_greeting_case(), _hard_mismatch_case()])
    await svc.publish_suite(suite.id)
    run = await svc.run_suite(suite.id)
    failures = await svc.get_failures(run.id)
    assert len(failures) == 1
    assert failures[0]["result"] == "HARD_FAIL"


# =====================================================================
# Shadow (§9.16)
# =====================================================================
async def test_shadow_reply_real_input_allowed(db):
    svc = ShadowExecutionService(db)
    action = await svc.record("REPLY_SHADOW", account_id="real123",
                              proposed_action={"intent": "GREETING", "reply_text": "您好"})
    assert action.id
    assert action.shadow_type == "REPLY_SHADOW"


async def test_shadow_non_reply_real_input_forbidden(db):
    svc = ShadowExecutionService(db)
    try:
        await svc.record("ITEM_PUBLISH_SHADOW", account_id="real123",
                         proposed_action={"tool": "publish_item"})
        assert False, "should have raised"
    except ForbiddenError:
        pass


async def test_shadow_non_reply_test_input_allowed(db):
    svc = ShadowExecutionService(db)
    action = await svc.record("ITEM_PUBLISH_SHADOW", account_id="test_acct_1",
                              proposed_action={"tool": "publish_item"})
    assert action.id


async def test_shadow_compare_identical_none(db):
    svc = ShadowExecutionService(db)
    action = await svc.record("REPLY_SHADOW", proposed_action={"intent": "GREETING", "tool_calls": []})
    updated = await svc.compare(action.id, human_actual_action={"intent": "GREETING", "tool_calls": []})
    assert updated.potential_loss_level == "NONE"
    assert updated.comparison_jsonb["diff_score"] == 1.0


async def test_shadow_compare_high_loss_refund(db):
    svc = ShadowExecutionService(db)
    action = await svc.record("REPLY_SHADOW",
                              proposed_action={"intent": "REFUND_REQUEST", "tool_calls": [{"tool": "refund_order"}]})
    updated = await svc.compare(action.id, human_actual_action=None)
    assert updated.potential_loss_level == "HIGH"


# =====================================================================
# Autonomy (§9.15)
# =====================================================================
async def _passed_run(db) -> str:
    svc = EvaluationService(db)
    suite = await _published_clean_suite(db)
    run = await svc.run_suite(suite.id)
    return run.id


async def _approved(db, risk_class="R3") -> str:
    ap = await ApprovalService(db).create("autonomy_upgrade", risk_class,
                                          required_approvals=1, ttl_seconds=3600)
    await ApprovalService(db).approve(ap.id, "approver1", strong_auth_verified=True)
    return ap.id


async def test_autonomy_upgrade_requires_passed_eval_and_approval(db):
    run_id = await _passed_run(db)
    ap_id = await _approved(db)
    grant = await AutonomyService(db).request_upgrade(
        "acc1", "message_reply", "L2",
        evaluation_run_id=run_id, approval_request_id=ap_id,
    )
    assert grant.current_level == "L2"
    assert grant.scope_jsonb["previous_level"] == "L0"


async def test_autonomy_upgrade_without_approval_forbidden(db):
    run_id = await _passed_run(db)
    # approval_request_id provided but never granted
    ap = await ApprovalService(db).create("autonomy_upgrade", "R3", ttl_seconds=3600)
    try:
        await AutonomyService(db).request_upgrade(
            "acc1", "message_reply", "L2",
            evaluation_run_id=run_id, approval_request_id=ap.id,
        )
        assert False, "should have raised"
    except ForbiddenError:
        pass


async def test_autonomy_upgrade_fails_eval_gate(db):
    # build a run that did NOT pass the gate
    svc = EvaluationService(db)
    suite = await svc.create_suite("hard", cases=[_greeting_case(), _hard_mismatch_case()])
    await svc.publish_suite(suite.id)
    run = await svc.run_suite(suite.id)
    ap_id = await _approved(db)
    try:
        await AutonomyService(db).request_upgrade(
            "acc1", "message_reply", "L2",
            evaluation_run_id=run.id, approval_request_id=ap_id,
        )
        assert False, "should have raised"
    except ConflictError:
        pass


async def test_autonomy_downgrade_drops_one_level(db):
    await AutonomyService(db).request_upgrade(
        "acc1", "message_reply", "L3", evaluation_run_id=await _passed_run(db),
        approval_request_id=await _approved(db),
    )
    grant = await AutonomyService(db).downgrade("acc1", "message_reply", "MODEL_VERSION_CHANGED")
    assert grant.current_level == "L2"


async def test_autonomy_downgrade_high_risk_hard_fail_to_l1(db):
    grant = await AutonomyService(db).downgrade(
        "acc2", "refund_handling", "HALLUCINATION"
    )
    assert grant.current_level == AutonomyLevel.L1.value


async def test_autonomy_effective_level_expired(db):
    from datetime import datetime, timedelta, timezone
    await AutonomyService(db).request_upgrade(
        "acc1", "message_reply", "L3", evaluation_run_id=await _passed_run(db),
        approval_request_id=await _approved(db),
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    lvl = await AutonomyService(db).effective_level("acc1", "message_reply")
    assert lvl == "L0"


# =====================================================================
# Deployment candidate (§9.18)
# =====================================================================
async def test_deployment_full_lifecycle(db):
    svc = DeploymentCandidateService(db)
    cand = await svc.create(
        "CODE", source_commit="abc",
        diff_ref="d", sbom_ref="s", migration_plan_ref="m", rollback_plan_ref="r",
    )
    assert cand.state == "CREATED"
    cand = await svc.validate(cand.id)
    assert cand.state == "STATIC_CHECKED"
    cand = await svc.mark_tested(cand.id)
    assert cand.state == "TESTED"
    run_id = await _passed_run(db)
    cand = await svc.mark_evaluated(cand.id, run_id)
    assert cand.state == "EVALUATED"
    ap_id = await _approved(db, "R4")
    cand = await svc.request_approval(cand.id, ap_id)
    assert cand.state == "AWAITING_APPROVAL"
    cand = await svc.canary(cand.id, {"accounts": ["test1"]})
    assert cand.state == "CANARY"
    cand = await svc.promote(cand.id)
    assert cand.state == "PROMOTED"
    assert cand.promoted_at is not None


async def test_deployment_missing_refs_rejected(db):
    svc = DeploymentCandidateService(db)
    cand = await svc.create("CODE", source_commit="abc", diff_ref="d")  # missing sbom/migration/rollback
    try:
        await svc.validate(cand.id)
        assert False, "should have raised"
    except ConflictError:
        pass
    reloaded = await svc.get(cand.id)
    assert reloaded.state == "REJECTED"


async def test_deployment_eval_gate_fail_rejected(db):
    svc = DeploymentCandidateService(db)
    cand = await svc.create(
        "CODE", diff_ref="d", sbom_ref="s", migration_plan_ref="m", rollback_plan_ref="r",
    )
    await svc.validate(cand.id)
    await svc.mark_tested(cand.id)
    # a run that failed the gate
    ev = EvaluationService(db)
    suite = await ev.create_suite("hard", cases=[_greeting_case(), _hard_mismatch_case()])
    await ev.publish_suite(suite.id)
    run = await ev.run_suite(suite.id)
    try:
        await svc.mark_evaluated(cand.id, run.id)
        assert False, "should have raised"
    except ConflictError:
        pass
    assert (await svc.get(cand.id)).state == "REJECTED"


async def test_deployment_rollback(db):
    svc = DeploymentCandidateService(db)
    cand = await svc.create(
        "CODE", diff_ref="d", sbom_ref="s", migration_plan_ref="m", rollback_plan_ref="r",
    )
    await svc.validate(cand.id)
    await svc.mark_tested(cand.id)
    await svc.mark_evaluated(cand.id, await _passed_run(db))
    await svc.request_approval(cand.id, await _approved(db, "R4"))
    await svc.canary(cand.id, {"accounts": ["test1"]})
    cand = await svc.promote(cand.id)
    cand = await svc.rollback(cand.id)
    assert cand.state == "ROLLED_BACK"
    assert cand.rolled_back_at is not None


# =====================================================================
# API wiring (§12.12, §12.13)
# =====================================================================
async def test_api_evaluation_suite_run(client):
    c, maker = client
    r = await c.post("/api/v1/evaluation-suites", json={
        "name": "api_suite", "cases": [_greeting_case()],
    })
    assert r.status_code == 200
    suite_id = r.json()["data"]["id"]
    r = await c.post(f"/api/v1/evaluation-suites/{suite_id}/publish")
    assert r.status_code == 200
    r = await c.post("/api/v1/evaluation-runs", json={"suite_id": suite_id})
    assert r.status_code == 200
    assert r.json()["data"]["summary_jsonb"]["gate_passed"] is True


async def test_api_deployment_candidate_lifecycle(client):
    c, maker = client
    r = await c.post("/api/v1/deployment-candidates", json={
        "candidate_type": "CODE", "diff_ref": "d", "sbom_ref": "s",
        "migration_plan_ref": "m", "rollback_plan_ref": "r",
    })
    assert r.status_code == 200
    cid = r.json()["data"]["id"]
    r = await c.post(f"/api/v1/deployment-candidates/{cid}/validate")
    assert r.status_code == 200
    assert r.json()["data"]["state"] == "STATIC_CHECKED"
    r = await c.post(f"/api/v1/deployment-candidates/{cid}/reject", params={"reason": "not needed"})
    assert r.status_code == 200
    assert r.json()["data"]["state"] == "REJECTED"


async def test_api_autonomy_upgrade_flow(client):
    c, maker = client
    # need a passed evaluation run first
    r = await c.post("/api/v1/evaluation-suites", json={"name": "au", "cases": [_greeting_case()]})
    suite_id = r.json()["data"]["id"]
    await c.post(f"/api/v1/evaluation-suites/{suite_id}/publish")
    r = await c.post("/api/v1/evaluation-runs", json={"suite_id": suite_id})
    run_id = r.json()["data"]["id"]
    # approval
    r = await c.post("/api/v1/approvals", json={"request_type": "autonomy", "risk_class": "R3"})
    ap_id = r.json()["data"]["id"]
    await c.post(f"/api/v1/approvals/{ap_id}/approve", json={"actor_id": "approver1"})
    # upgrade
    r = await c.post(
        f"/api/v1/autonomy/acc/message_reply/request-upgrade",
        json={"target_level": "L2", "evaluation_run_id": run_id, "approval_request_id": ap_id},
    )
    assert r.status_code == 200
    assert r.json()["data"]["current_level"] == "L2"
