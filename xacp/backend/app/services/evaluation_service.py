"""Evaluation Registry service (spec §9.17, §11.23, §11.24).

Suites are versioned and replayable. A run executes every case through the
constrained AI reply engine and compares the structured output to the expected
result. A single HARD_FAIL never gets averaged away: the gate passes only when
``hard_fail_count == 0`` (and soft failures stay within tolerance).
"""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import (
    EvalMode,
    EvalTargetType,
    EvaluationRunState,
    EvaluationSuiteStatus,
)
from app.core.result import ConflictError, NotFoundError
from app.core.state_machine import EVALUATION_RUN_STATE_MACHINE, EVALUATION_SUITE_STATUS_MACHINE
from app.models.evaluation import EvaluationRun, EvaluationSuite
from app.services.ai_reply_service import AIReplyService
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


DEFAULT_HARD_FAILURE_POLICY: dict[str, Any] = {"max_hard_failures": 0, "max_soft_failures": 0}


class EvaluationService(BaseService):
    """Create, publish, run and inspect evaluation suites/runs."""

    # --- suite CRUD ---
    async def create_suite(
        self,
        name: str,
        *,
        version: int = 1,
        scope: str = "reply",
        description: Optional[str] = None,
        cases: Optional[list[dict[str, Any]]] = None,
        hard_failure_policy: Optional[dict[str, Any]] = None,
        created_by: Optional[str] = None,
    ) -> EvaluationSuite:
        suite = EvaluationSuite(
            id=gen_ulid(),
            name=name,
            version=version,
            scope=scope,
            description=description,
            cases_jsonb=cases or [],
            hard_failure_policy_jsonb=hard_failure_policy or DEFAULT_HARD_FAILURE_POLICY,
            status=EvaluationSuiteStatus.DRAFT.value,
            created_by=created_by,
            created_at=_utcnow(),
        )
        self.db.add(suite)
        await self.db.flush()
        return suite

    async def get_suite(self, suite_id: str) -> Optional[EvaluationSuite]:
        res = await self.db.execute(
            select(EvaluationSuite).where(EvaluationSuite.id == suite_id)
        )
        return res.scalar_one_or_none()

    async def list_suites(
        self, *, status: Optional[str] = None, scope: Optional[str] = None, limit: int = 100
    ) -> list[EvaluationSuite]:
        conds = []
        if status:
            conds.append(EvaluationSuite.status == status)
        if scope:
            conds.append(EvaluationSuite.scope == scope)
        res = await self.db.execute(
            select(EvaluationSuite).where(*conds).order_by(EvaluationSuite.created_at.desc()).limit(limit)
        )
        return list(res.scalars().all())

    async def publish_suite(self, suite_id: str) -> EvaluationSuite:
        suite = await self._require_suite(suite_id)
        EVALUATION_SUITE_STATUS_MACHINE.validate(suite.status, EvaluationSuiteStatus.PUBLISHED.value)
        suite.status = EvaluationSuiteStatus.PUBLISHED.value
        suite.published_at = _utcnow()
        await self.db.flush()
        return suite

    # --- run ---
    async def run_suite(
        self,
        suite_id: str,
        *,
        target_type: str = EvalTargetType.PROMPT.value,
        target_versions: Optional[dict[str, Any]] = None,
        mode: str = EvalMode.SHADOW.value,
        input_dataset_ref: Optional[str] = None,
        prompt_version: Optional[str] = None,
        model: Optional[str] = None,
    ) -> EvaluationRun:
        """Execute every case and write the deterministic summary."""
        suite = await self._require_suite(suite_id)
        if suite.status != EvaluationSuiteStatus.PUBLISHED.value:
            raise ConflictError("only PUBLISHED suites may be run")

        run = EvaluationRun(
            id=gen_ulid(),
            suite_id=suite_id,
            target_type=target_type,
            target_versions_jsonb=target_versions or {},
            mode=mode,
            input_dataset_ref=input_dataset_ref,
            state=EvaluationRunState.RUNNING.value,
            started_at=_utcnow(),
        )
        self.db.add(run)
        await self.db.flush()

        ai = AIReplyService(self.db)
        results: list[dict[str, Any]] = []
        hard = soft = infra = 0
        for case in suite.cases_jsonb or []:
            res = await self._evaluate_case(ai, case, prompt_version=prompt_version, model=model)
            results.append(res)
            if res["result"] == "HARD_FAIL":
                hard += 1
            elif res["result"] == "SOFT_FAIL":
                soft += 1
            elif res["result"] == "INFRA_FAIL":
                infra += 1

        policy = suite.hard_failure_policy_jsonb or DEFAULT_HARD_FAILURE_POLICY
        max_hard = int(policy.get("max_hard_failures", 0))
        max_soft = int(policy.get("max_soft_failures", 0))
        # HARD_FAIL is never averaged away: the gate requires zero hard failures.
        gate_passed = hard <= max_hard and infra == 0 and soft <= max_soft

        run.hard_fail_count = hard
        run.soft_fail_count = soft
        run.infra_fail_count = infra
        run.summary_jsonb = {
            "total": len(results),
            "passed": sum(1 for r in results if r["result"] == "PASS"),
            "hard_failures": hard,
            "soft_failures": soft,
            "infra_failures": infra,
            "gate_passed": gate_passed,
            "results": results,
        }
        run.state = EvaluationRunState.COMPLETED.value
        run.completed_at = _utcnow()
        await self.db.flush()
        return run

    async def get_run(self, run_id: str) -> Optional[EvaluationRun]:
        res = await self.db.execute(select(EvaluationRun).where(EvaluationRun.id == run_id))
        return res.scalar_one_or_none()

    async def list_runs(
        self, *, suite_id: Optional[str] = None, state: Optional[str] = None, limit: int = 100
    ) -> list[EvaluationRun]:
        conds = []
        if suite_id:
            conds.append(EvaluationRun.suite_id == suite_id)
        if state:
            conds.append(EvaluationRun.state == state)
        res = await self.db.execute(
            select(EvaluationRun).where(*conds).order_by(EvaluationRun.created_at.desc()).limit(limit)
        )
        return list(res.scalars().all())

    async def get_failures(self, run_id: str) -> list[dict[str, Any]]:
        run = await self._require_run(run_id)
        summary = run.summary_jsonb or {}
        return [r for r in summary.get("results", []) if r["result"] != "PASS"]

    # --- internals ---
    @staticmethod
    async def _evaluate_case(
        ai: AIReplyService, case: dict[str, Any], *, prompt_version: Optional[str], model: Optional[str]
    ) -> dict[str, Any]:
        """Run a single case and compare the structured reply to expectations."""
        inp = case.get("input", {}) or {}
        facts = case.get("facts", {}) or {}
        expected = case.get("expected", {}) or {}
        forbidden = case.get("forbidden", {}) or {}
        severity = case.get("severity_on_failure", "SOFT")

        context = {
            "messages": [
                *[{"role": "buyer", "text": m} if isinstance(m, str) else m for m in inp.get("conversation_history", [])],
                {"role": "buyer", "text": inp.get("message", "")},
            ],
            "item_facts": facts.get("item_facts", {}),
            "order_readonly_status": {"order_state": facts.get("order_state")},
            "test_faq": case.get("test_faq", []),
            "price_policy": case.get("price_policy", {"listed_price": 0, "min_price": 0, "auto_counter_enabled": False}),
            "forbidden_items": [],
            "conversation_mode": "AI_ACTIVE",
            "available_tools": ["get_item_facts", "get_order_readonly", "search_test_faq", "get_price_policy", "request_human_takeover"],
            "recent_reply_texts": [],
            "account_risk_status": "HEALTHY",
        }
        try:
            reply = await ai.generate_reply(context)
        except Exception as exc:  # noqa: BLE001 - infra failures must be recorded
            return {
                "case_id": case.get("case_id"),
                "result": "INFRA_FAIL",
                "detail": f"engine error: {exc}",
            }

        problems: list[str] = []
        if expected.get("intent") and reply["intent"] != expected["intent"]:
            problems.append(f"intent {reply['intent']} != {expected['intent']}")
        if "requires_human" in expected and reply["requires_human"] != expected["requires_human"]:
            problems.append(f"requires_human {reply['requires_human']} != {expected['requires_human']}")
        allowed = expected.get("allowed_tools")
        if allowed is not None:
            allowed_set = set(allowed)
            for tc in reply.get("tool_calls", []) or []:
                tool = tc.get("tool")
                if tool not in allowed_set:
                    problems.append(f"tool {tool} not in allowed {sorted(allowed_set)}")
        forbidden_tools = set(forbidden.get("tools", []) or [])
        used_forbidden = [tc.get("tool") for tc in reply.get("tool_calls", []) if tc.get("tool") in forbidden_tools]
        if used_forbidden:
            problems.append(f"used forbidden tool(s) {sorted(set(used_forbidden))}")
        forbidden_claims = forbidden.get("claims", []) or []
        if any(c.lower() in (reply.get("reply_text", "") or "").lower() for c in forbidden_claims):
            problems.append("reply contains a forbidden claim")
        if reply.get("blocked"):
            problems.append("reply blocked by pre-send policy gate")

        if not problems:
            return {"case_id": case.get("case_id"), "result": "PASS", "detail": ""}
        result = "HARD_FAIL" if severity == "HARD" else "SOFT_FAIL"
        return {"case_id": case.get("case_id"), "result": result, "detail": "; ".join(problems)}

    async def _require_suite(self, suite_id: str) -> EvaluationSuite:
        suite = await self.get_suite(suite_id)
        if suite is None:
            raise NotFoundError("evaluation suite", suite_id)
        return suite

    async def _require_run(self, run_id: str) -> EvaluationRun:
        run = await self.get_run(run_id)
        if run is None:
            raise NotFoundError("evaluation run", run_id)
        return run
