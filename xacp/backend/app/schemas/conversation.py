"""Pydantic schemas for conversations and messages (spec §9.5, §11.6, §11.7, §12.3)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# === Conversations ===

class ConversationCreate(BaseModel):
    platform_conversation_id: Optional[str] = None
    buyer_platform_id: Optional[str] = None
    item_id: Optional[str] = None
    order_id: Optional[str] = None
    mode: str = "AI_ACTIVE"
    auto_reply_enabled: bool = True


class ConversationModeUpdate(BaseModel):
    mode: str
    reason: Optional[str] = None


class ConversationBind(BaseModel):
    buyer_platform_id: Optional[str] = None
    item_id: Optional[str] = None
    order_id: Optional[str] = None


class ConversationRead(BaseModel):
    id: str
    account_id: str
    platform_conversation_id: Optional[str] = None
    buyer_platform_id: Optional[str] = None
    item_id: Optional[str] = None
    order_id: Optional[str] = None
    mode: str
    auto_reply_enabled: bool
    last_message_at: Optional[datetime] = None
    human_takeover_at: Optional[datetime] = None
    human_takeover_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# === Messages ===

class MessageIngest(BaseModel):
    """Inbound message from adapter (buyer / system)."""
    platform_message_id: Optional[str] = None
    direction: str = "INBOUND"
    sender_type: str = "BUYER"
    content_type: str = "TEXT"
    content: Dict[str, Any] = Field(default_factory=dict)
    source: Optional[str] = None


class MessageSend(BaseModel):
    """Outbound message (human reply or AI auto-reply)."""
    content: Dict[str, Any] = Field(default_factory=dict)
    content_type: str = "TEXT"
    recipient_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    automated: bool = False


class MessageRead(BaseModel):
    id: str
    conversation_id: str
    platform_message_id: Optional[str] = None
    direction: str
    sender_type: str
    content_type: str
    content_jsonb: Dict[str, Any]
    source: Optional[str] = None
    status: str
    sent_at: Optional[datetime] = None
    received_at: Optional[datetime] = None

    model_config = {"from_attributes": True}
