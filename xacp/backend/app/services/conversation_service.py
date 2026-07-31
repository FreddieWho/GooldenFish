"""Conversation service: threads, mode state machine, human takeover / AI recovery.

Implements spec §9.5 (会话模式, 人工接管规则) and §11.6 (conversations).

Mode transitions follow CONVERSATION_MODE_MACHINE. The critical invariant from the
spec: once a conversation is in HUMAN_ACTIVE (taken over), AI must NOT send until the
owner explicitly recovers AI (recover_ai).
"""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import ActorType, ConversationMode
from app.core.result import ForbiddenError, NotFoundError, ValidationError
from app.core.state_machine import CONVERSATION_MODE_MACHINE, InvalidTransitionError
from app.models.account import XianyuAccount
from app.models.conversation import Conversation
from app.schemas.conversation import ConversationCreate
from app.services.base import BaseService


class ConversationService(BaseService):
    """Manage conversation threads, modes, bindings, and AI/human handoff."""

    async def create(
        self, account_id: str, data: ConversationCreate, actor_id: Optional[str] = None
    ) -> Conversation:
        conv = Conversation(
            id=gen_ulid(),
            account_id=account_id,
            platform_conversation_id=data.platform_conversation_id,
            buyer_platform_id=data.buyer_platform_id,
            item_id=data.item_id,
            order_id=data.order_id,
            mode=data.mode,
            auto_reply_enabled=data.auto_reply_enabled,
        )
        self.db.add(conv)
        await self.db.flush()
        await self.audit(
            action="CONV_CREATE",
            actor_id=actor_id,
            resource_type="conversations",
            resource_id=conv.id,
            input_data=data.model_dump(),
            result="SUCCESS",
        )
        return conv

    async def get(self, conversation_id: str) -> Optional[Conversation]:
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_account(
        self, account_id: str, mode: Optional[str] = None
    ) -> list[Conversation]:
        stmt = select(Conversation).where(Conversation.account_id == account_id)
        if mode:
            stmt = stmt.where(Conversation.mode == mode)
        stmt = stmt.order_by(Conversation.last_message_at.desc().nullslast())
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def set_mode(
        self, conversation_id: str, new_mode: str, actor_id: Optional[str] = None, reason: Optional[str] = None
    ) -> Conversation:
        conv = await self.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)
        old = conv.mode
        CONVERSATION_MODE_MACHINE.validate(old, new_mode)
        conv.mode = new_mode
        # leaving HUMAN_ACTIVE clears the takeover marker
        if old == ConversationMode.HUMAN_ACTIVE.value and new_mode != ConversationMode.HUMAN_ACTIVE.value:
            conv.human_takeover_at = None
            conv.human_takeover_by = None
        await self.db.flush()
        await self.audit(
            action="CONV_SET_MODE",
            actor_id=actor_id,
            resource_type="conversations",
            resource_id=conversation_id,
            input_data={"from": old, "to": new_mode, "reason": reason},
            result="SUCCESS",
        )
        return conv

    async def human_takeover(
        self, conversation_id: str, actor_id: Optional[str] = None, reason: Optional[str] = None
    ) -> Conversation:
        """Force a human takeover (spec §9.5 人工接管规则)."""
        conv = await self.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)
        old = conv.mode
        CONVERSATION_MODE_MACHINE.validate(old, ConversationMode.HUMAN_ACTIVE.value)
        conv.mode = ConversationMode.HUMAN_ACTIVE.value
        now = datetime.now(timezone.utc)
        conv.human_takeover_at = now
        conv.human_takeover_by = actor_id
        await self.db.flush()
        await self.audit(
            action="CONV_HUMAN_TAKEOVER",
            actor_id=actor_id,
            resource_type="conversations",
            resource_id=conversation_id,
            input_data={"from": old, "reason": reason},
            result="SUCCESS",
        )
        return conv

    async def recover_ai(self, conversation_id: str, actor_id: Optional[str] = None) -> Conversation:
        """Owner explicitly returns the thread to AI (spec §9.5: 恢复 AI)."""
        conv = await self.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)
        if conv.mode != ConversationMode.HUMAN_ACTIVE.value:
            raise ValidationError(f"recover_ai requires HUMAN_ACTIVE, current mode {conv.mode}")
        return await self.set_mode(conversation_id, ConversationMode.AI_ACTIVE.value, actor_id, "recover_ai")

    async def set_auto_reply(self, conversation_id: str, enabled: bool, actor_id: Optional[str] = None) -> Conversation:
        conv = await self.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)
        conv.auto_reply_enabled = enabled
        await self.db.flush()
        await self.audit(
            action="CONV_SET_AUTOREPLY",
            actor_id=actor_id,
            resource_type="conversations",
            resource_id=conversation_id,
            input_data={"auto_reply_enabled": enabled},
            result="SUCCESS",
        )
        return conv

    async def bind(
        self,
        conversation_id: str,
        buyer_platform_id: Optional[str] = None,
        item_id: Optional[str] = None,
        order_id: Optional[str] = None,
        actor_id: Optional[str] = None,
    ) -> Conversation:
        conv = await self.get(conversation_id)
        if conv is None:
            raise NotFoundError("conversation", conversation_id)
        if buyer_platform_id is not None:
            conv.buyer_platform_id = buyer_platform_id
        if item_id is not None:
            conv.item_id = item_id
        if order_id is not None:
            conv.order_id = order_id
        await self.db.flush()
        await self.audit(
            action="CONV_BIND",
            actor_id=actor_id,
            resource_type="conversations",
            resource_id=conversation_id,
            input_data={"buyer_platform_id": buyer_platform_id, "item_id": item_id, "order_id": order_id},
            result="SUCCESS",
        )
        return conv

    async def touch_last_message(self, conversation_id: str, ts: Optional[datetime] = None) -> None:
        conv = await self.get(conversation_id)
        if conv is None:
            return
        conv.last_message_at = ts or datetime.now(timezone.utc)
        await self.db.flush()

    async def _get_account(self, account_id: str) -> XianyuAccount:
        stmt = select(XianyuAccount).where(XianyuAccount.id == account_id)
        res = await self.db.execute(stmt)
        acct = res.scalar_one_or_none()
        if acct is None:
            raise NotFoundError("account", account_id)
        return acct
