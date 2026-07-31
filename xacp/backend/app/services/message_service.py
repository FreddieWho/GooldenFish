"""Message service: ingest (dedup), send (guards), read, search.

Implements spec §9.5 (消息去重, 系统消息和买家消息分类, 人工接管, 自动回复开关, 已读,
原始消息查看) and §11.7 (messages).

Inbound messages are de-duplicated by (conversation_id, platform_message_id) and may
trigger a human takeover when they match the spec §9.5 trigger rules. Outbound messages
are guarded by conversation mode (AI must not send during HUMAN_ACTIVE / PAUSED /
CLOSED), account write-enabled, and the MESSAGE_SEND circuit breaker. The actual adapter
dispatch is simulated as a synchronous success (real dispatch goes through the outbox).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.base import gen_ulid
from app.core.constants import (
    ActorType,
    CircuitScope,
    ConversationMode,
    MessageContentType,
    MessageDirection,
    MessageSenderType,
)
from app.core.idempotency import generate_idempotency_key
from app.core.result import CircuitOpenError, ForbiddenError, NotFoundError
from app.core.state_machine import CONVERSATION_MODE_MACHINE
from app.models.account import XianyuAccount
from app.models.conversation import Conversation, Message
from app.schemas.conversation import MessageIngest, MessageSend
from app.services.base import BaseService
from app.services.circuit_service import CircuitService
from app.services.conversation_service import ConversationService

# Keywords that force a human takeover per spec §9.5 (退款/投诉/侵权/法律/隐私/付款/账号).
_TAKEOVER_KEYWORDS = ("退款", "投诉", "侵权", "法律", "隐私", "付款", "账号", "远程控制")


def _text_of(content: Dict[str, Any]) -> str:
    """Best-effort extract human-readable text from a content_jsonb payload."""
    if not isinstance(content, dict):
        return ""
    if "text" in content:
        return str(content["text"])
    if "content" in content:
        return str(content["content"])
    return ""


class MessageService(BaseService):
    """Ingest, dedup, send, and read messages within conversations."""

    def __init__(self, db, circuit: Optional[CircuitService] = None):
        super().__init__(db)
        self.circuit = circuit or CircuitService(db)
        self.conversations = ConversationService(db)

    # --- Ingest (inbound) ---

    async def ingest(
        self, conversation_id: str, payload: Any, actor_id: Optional[str] = None
    ) -> Message:
        """Persist an inbound message, de-duplicate, and eval takeover triggers."""
        conv = await self.conversations.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)

        data = self._extract(payload)
        platform_message_id = data.get("platform_message_id")
        direction = data.get("direction") or MessageDirection.INBOUND.value
        sender_type = data.get("sender_type") or MessageSenderType.BUYER.value
        content_type = data.get("content_type") or MessageContentType.TEXT.value
        content = data.get("content") or {}
        source = data.get("source")

        # 1) De-duplicate by (conversation_id, platform_message_id)
        existing = await self._find_existing(conversation_id, platform_message_id)
        if existing is not None:
            await self.audit(
                action="MSG_INGEST_DUPLICATE",
                actor_id=actor_id,
                resource_type="messages",
                resource_id=existing.id,
                input_data={"conversation_id": conversation_id, "platform_message_id": platform_message_id},
                result="SUCCESS",
            )
            return existing

        # 2) Persist raw message (event-first: keep originals)
        msg = Message(
            id=gen_ulid(),
            conversation_id=conversation_id,
            platform_message_id=platform_message_id,
            direction=direction,
            sender_type=sender_type,
            content_type=content_type,
            content_jsonb=content,
            source=source,
            status="RECEIVED",
            received_at=datetime.now(timezone.utc),
        )
        self.db.add(msg)
        try:
            await self.db.flush()
        except IntegrityError:
            await self.db.rollback()
            dup = await self._find_existing(conversation_id, platform_message_id)
            if dup is not None:
                return dup
            raise

        await self.conversations.touch_last_message(conversation_id, msg.received_at)
        await self.audit(
            action="MSG_INGEST",
            actor_type=ActorType.ADAPTER.value,
            actor_id=actor_id,
            resource_type="messages",
            resource_id=msg.id,
            input_data={"conversation_id": conversation_id, "direction": direction,
                        "sender_type": sender_type, "platform_message_id": platform_message_id},
            result="SUCCESS",
        )

        # 3) Evaluate human-takeover triggers (spec §9.5)
        if self._should_takeover(msg, conv):
            await self.conversations.human_takeover(
                conversation_id, actor_id=actor_id, reason="auto-trigger: inbound risk signal"
            )
        return msg

    # --- Send (outbound) ---

    async def send(
        self,
        conversation_id: str,
        payload: Any,
        actor_id: Optional[str] = None,
    ) -> Message:
        conv = await self.conversations.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)
        account = await self._get_account(conv.account_id)

        data = self._extract_send(payload)
        automated = data["automated"]

        # 1) Human takeover: AI must not send without explicit recovery (spec §9.5)
        if conv.mode == ConversationMode.HUMAN_ACTIVE.value and automated:
            raise ForbiddenError("AI is blocked while conversation is in HUMAN_ACTIVE")
        # 2) Paused / closed threads reject outbound
        if conv.mode in (ConversationMode.PAUSED.value, ConversationMode.CLOSED.value):
            raise ForbiddenError(f"cannot send in mode {conv.mode}")
        # 3) account writes must be enabled
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        # 4) circuit breaker
        if await self.circuit.is_open(CircuitScope.ACCOUNT.value, account.id, "MESSAGE_SEND"):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, "MESSAGE_SEND")

        # 5) exactly-once per idempotency key
        idem = data["idempotency_key"] or generate_idempotency_key("msg")
        existing = await self._find_existing(conversation_id, None, idempotency_key=idem)
        if existing is not None:
            return existing

        sender_type = MessageSenderType.AI.value if automated else MessageSenderType.SELLER.value
        msg = Message(
            id=gen_ulid(),
            conversation_id=conversation_id,
            platform_message_id=idem,  # outbound id used for dedup until adapter returns real id
            direction=MessageDirection.OUTBOUND.value,
            sender_type=sender_type,
            content_type=data["content_type"],
            content_jsonb=data["content"],
            source="ai" if automated else "human",
            status="SENT",
            sent_at=datetime.now(timezone.utc),
        )
        self.db.add(msg)
        await self.db.flush()
        await self.conversations.touch_last_message(conversation_id, msg.sent_at)
        await self.audit(
            action="MSG_SEND",
            actor_type=ActorType.AI.value if automated else ActorType.USER.value,
            actor_id=actor_id,
            resource_type="messages",
            resource_id=msg.id,
            input_data={"conversation_id": conversation_id, "automated": automated,
                        "recipient_id": data["recipient_id"]},
            result="SUCCESS",
        )
        return msg

    # --- Reads ---

    async def get(self, message_id: str) -> Optional[Message]:
        stmt = select(Message).where(Message.id == message_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_conversation(self, conversation_id: str, limit: int = 200) -> list[Message]:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.received_at.asc().nullslast(), Message.sent_at.asc().nullslast())
            .limit(limit)
        )
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def mark_read(self, message_id: str, actor_id: Optional[str] = None) -> Message:
        msg = await self.get(message_id)
        if msg is None:
            raise NotFoundError("message", message_id)
        msg.status = "READ"
        await self.db.flush()
        await self.audit(
            action="MSG_READ",
            actor_id=actor_id,
            resource_type="messages",
            resource_id=message_id,
            result="SUCCESS",
        )
        return msg

    async def search(self, conversation_id: str, keyword: str) -> list[Message]:
        """Case-sensitive substring search over message text (spec §9.5 消息搜索)."""
        msgs = await self.list_for_conversation(conversation_id)
        kw = keyword.lower()
        return [m for m in msgs if kw in _text_of(m.content_jsonb).lower()]

    # --- Internals ---

    def _should_takeover(self, msg: Message, conv: Conversation) -> bool:
        if conv.mode == ConversationMode.HUMAN_ACTIVE.value:
            return False
        # Owner activity detected from the native client (SYSTEM sender on owner side)
        if msg.sender_type == MessageSenderType.SYSTEM.value:
            return True
        text = _text_of(msg.content_jsonb)
        return any(k in text for k in _TAKEOVER_KEYWORDS)

    async def _find_existing(
        self, conversation_id: str, platform_message_id: Optional[str], idempotency_key: Optional[str] = None
    ) -> Optional[Message]:
        stmt = select(Message).where(Message.conversation_id == conversation_id)
        if idempotency_key is not None:
            # outbound dedup: match by platform_message_id carrying the idempotency key
            stmt = stmt.where(Message.platform_message_id == idempotency_key)
        elif platform_message_id is not None:
            stmt = stmt.where(Message.platform_message_id == platform_message_id)
        else:
            return None
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def _get_account(self, account_id: str) -> XianyuAccount:
        stmt = select(XianyuAccount).where(XianyuAccount.id == account_id)
        res = await self.db.execute(stmt)
        acct = res.scalar_one_or_none()
        if acct is None:
            raise NotFoundError("account", account_id)
        return acct

    @staticmethod
    def _extract(payload: Any) -> Dict[str, Any]:
        if isinstance(payload, dict):
            return payload
        # pydantic schemas expose model_dump()
        if hasattr(payload, "model_dump"):
            return payload.model_dump()
        if hasattr(payload, "data"):
            return getattr(payload, "data") or {}
        if hasattr(payload, "to_dict"):
            d = payload.to_dict()
            # AdapterResult.to_dict nests under "data" for success results
            return d.get("data", d) if isinstance(d, dict) else {}
        raise TypeError("payload must be a dict, pydantic model, or AdapterResult")

    @staticmethod
    def _extract_send(payload: Any) -> Dict[str, Any]:
        if isinstance(payload, MessageSend):
            return payload.model_dump()
        if isinstance(payload, dict):
            return payload
        raise TypeError("send payload must be MessageSend or dict")
