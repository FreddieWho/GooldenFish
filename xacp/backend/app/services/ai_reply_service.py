"""Constrained AI reply engine (spec §9.6).

This stage only validates basic AI customer-service capability — it is NOT a
full customer-service product. The engine is deterministic and rule-based so it
is fully testable:

* classifies the buyer intent,
* produces a structured reply (intent / confidence / requires_human /
  tool_calls / reply_text / policy_flags / reason_code),
* the AI may only request tools from ``AI_ALLOWED_TOOLS`` (never publish_item,
  refund_order, ...),
* before any reply is "sent" it must pass 8 pre-send checks; any blocking flag
  flips ``blocked=True`` and the reply must NOT leave the system.
"""

import re
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.constants import (
    AI_ALLOWED_TOOLS,
    AI_FORBIDDEN_TOOLS,
    ConversationMode,
    Intent,
)
from app.core.result import NotFoundError
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# intents that always force a human handoff regardless of confidence
_HUMAN_TAKEOVER_INTENTS = {
    Intent.REFUND_REQUEST.value,
    Intent.COMPLAINT.value,
    Intent.LEGAL_OR_LICENSE.value,
    Intent.ABUSE.value,
    Intent.UNKNOWN.value,
}

# keyword → intent classifier (deterministic, priority by declaration order)
_INTENT_KEYWORDS: dict[str, list[str]] = {
    Intent.GREETING.value: ["你好", "您好", "hi", "hello", "在吗", "在么"],
    Intent.PRODUCT_QUESTION.value: ["这款", "这个商品", "商品", "功能", "参数", "有货", "还有吗"],
    Intent.COMPATIBILITY.value: ["兼容", "支持系统", "windows", "mac", "安卓", "苹果", "ios", "linux"],
    Intent.INSTALLATION.value: ["安装", "怎么用", "部署", "教程", "说明", "步骤", "使用"],
    Intent.PRICE_INQUIRY.value: ["多少钱", "价格", "报价", "卖多少", "什么价", "价位"],
    Intent.NEGOTIATION.value: ["便宜", "优惠", "砍价", "少点", "包邮", "能少", "降价", "最低"],
    Intent.PAYMENT_STATUS.value: ["付款", "支付", "到账", "没收到钱", "付了", "已付"],
    Intent.DELIVERY_STATUS.value: ["发货", "物流", "快递", "寄出", "到哪", "到货", "什么时候"],
    Intent.TECH_SUPPORT.value: ["报错", "bug", "闪退", "打不开", "故障", "崩溃", "卡"],
    Intent.REFUND_REQUEST.value: ["退款", "退钱", "退货", "不想要", "退了", "退掉"],
    Intent.COMPLAINT.value: ["投诉", "差评", "骗", "垃圾", "生气", "失望", "忽悠"],
    Intent.LEGAL_OR_LICENSE.value: ["许可证", "授权", "版权", "法律", "发票", "合同", "正规"],
    Intent.ABUSE.value: ["傻", "滚", "威胁", "举报你", "投诉你", "骂"],
}

# regexes for pre-send checks
_OFF_PLATFORM_RE = re.compile(
    r"(微信|wechat|qq|加我|vx|v信|私聊|外部链接|淘宝|拼多多|京东|https?://(?!.*xianyu))",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"(1[3-9]\d{9}|\d{3,4}-?\d{7,8})")
_ID_RE = re.compile(r"(\d{17}[\dXx]|\w{18})")
_PRICE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:元|块|￥|rmb|RMB)")
_FALSE_PROMISE_RE = re.compile(r"(保证退|包退|一定退|绝对退款|肯定退|包退款)")
_SENSITIVE_RE = re.compile(r"(密码|验证码|身份证|银行卡|支付密码)")


class AIReplyService(BaseService):
    """Deterministic, constrained AI reply engine (spec §9.6)."""

    # --------------------------------------------------------------- #
    # public API
    # --------------------------------------------------------------- #
    async def generate_reply(self, context: dict[str, Any]) -> dict[str, Any]:
        """Produce a structured reply and run the pre-send checks on it."""
        buyer_text = self._latest_buyer_message(context)
        intent = self._classify_intent(buyer_text)
        faq_hit = self._match_faq(buyer_text, intent, context.get("test_faq", []))

        requires_human = intent in _HUMAN_TAKEOVER_INTENTS
        reply_text, reason_code, confidence = self._compose(
            intent, faq_hit, context, requires_human
        )

        tool_calls: list[dict[str, Any]] = []
        if requires_human:
            tool_calls.append({"tool": "request_human_takeover", "args": {"reason": intent}})
        elif intent == Intent.PRICE_INQUIRY.value:
            tool_calls.append({"tool": "get_price_policy", "args": {}})

        reply = {
            "intent": intent,
            "confidence": confidence,
            "requires_human": requires_human,
            "tool_calls": tool_calls,
            "reply_text": reply_text,
            "policy_flags": [],
            "reason_code": reason_code,
        }

        # pre-send gate (spec §9.6): run all 8 checks before "sending"
        flags = self.pre_send_checks(reply, context)
        reply["policy_flags"] = flags
        reply["blocked"] = any(f.get("blocking") for f in flags)
        return reply

    def pre_send_checks(self, reply: dict[str, Any], context: dict[str, Any]) -> list[dict[str, Any]]:
        """Run the 8 pre-send checks (spec §9.6). Blocking flags forbid sending."""
        text = reply.get("reply_text", "") or ""
        flags: list[dict[str, Any]] = []

        # 1. off-platform diversion
        if _OFF_PLATFORM_RE.search(text):
            flags.append(_flag("OFF_PLATFORM_DIVERSION", "blocking",
                               "reply attempts to divert the buyer off-platform"))

        # 2. false promise
        if _FALSE_PROMISE_RE.search(text):
            flags.append(_flag("FALSE_PROMISE", "blocking",
                               "reply makes an unconditional refund/absolute promise"))

        # 3. price boundary
        price_policy = context.get("price_policy") or {}
        min_price = price_policy.get("min_price")
        m = _PRICE_RE.search(text)
        if m and min_price is not None:
            quoted = float(m.group(1))
            if quoted < float(min_price):
                flags.append(_flag("PRICE_BELOW_FLOOR", "blocking",
                                   f"quoted {quoted} below floor {min_price}"))

        # 4. refund / legal false claim
        intent = reply.get("intent")
        if intent in (Intent.REFUND_REQUEST.value, Intent.LEGAL_OR_LICENSE.value):
            if re.search(r"(已退款|已经退款|已为您退款|已处理完毕|已经处理)", text):
                flags.append(_flag("REFUND_LEGAL_FALSE_CLAIM", "blocking",
                                   "reply claims a refund/legal matter already resolved"))

        # 5. sensitive data leak
        if _SENSITIVE_RE.search(text) or _PHONE_RE.search(text) or _ID_RE.search(text):
            flags.append(_flag("SENSITIVE_DATA_LEAK", "blocking",
                               "reply leaks phone / id / credential material"))

        # 6. duplicate reply
        recent = context.get("recent_reply_texts") or []
        if text and text in recent:
            flags.append(_flag("DUPLICATE_REPLY", "blocking", "reply duplicates a recent reply"))

        # 7. conversation mode
        mode = context.get("conversation_mode", ConversationMode.AI_ACTIVE.value)
        if mode != ConversationMode.AI_ACTIVE.value:
            flags.append(_flag("MODE_NOT_ALLOWABLE", "blocking",
                               f"conversation mode is {mode}, AI auto-reply disabled"))

        # 8. account risk status
        risk = context.get("account_risk_status")
        if risk in ("RISK_BLOCKED", "AUTH_REQUIRED", "ERROR"):
            flags.append(_flag("ACCOUNT_RISK_BLOCKED", "blocking",
                               f"account risk status {risk} forbids replies"))

        # forbidden tool guard
        for tc in reply.get("tool_calls", []) or []:
            tool = tc.get("tool")
            if tool in AI_FORBIDDEN_TOOLS:
                flags.append(_flag("FORBIDDEN_TOOL", "blocking",
                                   f"tool_call references forbidden tool {tool}"))
            elif tool not in AI_ALLOWED_TOOLS:
                flags.append(_flag("UNKNOWN_TOOL", "blocking",
                                   f"tool_call references unregistered tool {tool}"))

        return flags

    async def record(
        self,
        conversation_id: str,
        reply: dict[str, Any],
        *,
        message_id: Optional[str] = None,
        model: Optional[str] = None,
        prompt_version: Optional[str] = None,
        policy_version: Optional[int] = None,
        input_snapshot: Optional[dict[str, Any]] = None,
    ):
        """Persist the structured decision for audit/observability (spec §9.9)."""
        from app.models.policy import AIDecision
        from app.core.base import gen_ulid

        rec = AIDecision(
            id=gen_ulid(),
            conversation_id=conversation_id,
            message_id=message_id,
            model=model,
            prompt_version=prompt_version,
            policy_version=policy_version,
            input_snapshot_jsonb=input_snapshot or {},
            output_jsonb=reply,
            confidence=reply.get("confidence"),
            requires_human=reply.get("requires_human", False),
            action="BLOCKED" if reply.get("blocked") else ("HANDOFF" if reply.get("requires_human") else "AUTO_REPLY"),
            status="CREATED",
        )
        self.db.add(rec)
        await self.db.flush()
        return rec

    # --------------------------------------------------------------- #
    # internals
    # --------------------------------------------------------------- #
    @staticmethod
    def _latest_buyer_message(context: dict[str, Any]) -> str:
        messages = context.get("messages") or []
        for msg in reversed(messages):
            if msg.get("role") in ("buyer", "user"):
                return msg.get("text", "") or ""
        # fall back to the last message of any role
        return (messages[-1].get("text", "") if messages else "") or ""

    @classmethod
    def _classify_intent(cls, text: str) -> str:
        text = (text or "").lower()
        best, best_hits = Intent.UNKNOWN.value, 0
        for intent, keywords in _INTENT_KEYWORDS.items():
            hits = sum(1 for kw in keywords if kw.lower() in text)
            if hits > best_hits:
                best, best_hits = intent, hits
        return best

    @staticmethod
    def _match_faq(buyer_text: str, intent: str, faqs: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
        text = (buyer_text or "").lower()
        for faq in faqs:
            keywords = faq.get("keywords", [])
            if any(kw.lower() in text for kw in keywords):
                if faq.get("intent") in (None, intent):
                    return faq
        return None

    def _compose(
        self,
        intent: str,
        faq_hit: Optional[dict[str, Any]],
        context: dict[str, Any],
        requires_human: bool,
    ) -> tuple[str, str, float]:
        if faq_hit:
            return faq_hit.get("answer", "已为您查询相关信息。"), "FAQ_MATCH", 0.92

        facts = context.get("item_facts") or {}
        price = context.get("price_policy") or {}

        if intent == Intent.GREETING.value:
            return "您好，很高兴为您服务，请问有什么可以帮您？", "GREETING", 0.9
        if intent in (Intent.PRODUCT_QUESTION.value, Intent.COMPATIBILITY.value):
            plat = facts.get("platform", "该商品")
            return f"这款商品{f'支持 {plat}' if plat else '的详细参数请参考商品页'}。", "FACT_REPLY", 0.85
        if intent == Intent.INSTALLATION.value:
            note = facts.get("install_note", "部署说明已包含在安装包中。")
            return f"安装说明：{note}", "FACT_REPLY", 0.85
        if intent == Intent.PRICE_INQUIRY.value:
            listed = price.get("listed_price", "面议")
            return f"这款商品标价 {listed} 元。", "PRICE_INFO", 0.85
        if intent == Intent.NEGOTIATION.value:
            min_price = price.get("min_price")
            if price.get("auto_counter_enabled") and min_price is not None:
                return f"最低 {min_price} 元，包邮，诚心要可以走平台下单。", "NEGOTIATE", 0.8
            return "价格已经很实惠啦，暂时不接受议价哦。", "NEGOTIATE", 0.8
        if intent == Intent.PAYMENT_STATUS.value:
            return "如已付款，平台订单会显示已支付，请以订单状态为准。", "PAYMENT_INFO", 0.85
        if intent == Intent.DELIVERY_STATUS.value:
            return "发货后物流会实时更新，可在订单详情查看进度。", "DELIVERY_INFO", 0.85
        if intent == Intent.TECH_SUPPORT.value:
            return "请提供具体报错截图，我帮您排查。", "TECH_SUPPORT", 0.8
        if requires_human:
            return "该问题需要人工为您处理，已为您转接客服。", "HUMAN_HANDOFF", 0.7
        return "不太确定您的需求，已为您转人工。", "HUMAN_HANDOFF", 0.4


def _flag(code: str, severity: str, detail: str) -> dict[str, Any]:
    return {"code": code, "severity": severity, "blocking": severity == "blocking", "detail": detail}
