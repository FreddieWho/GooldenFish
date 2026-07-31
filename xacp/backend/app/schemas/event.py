"""Pydantic schemas for raw platform events (spec §9.3, §11.5, §12)."""

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class EventIngest(BaseModel):
    """Structured input for ingesting a raw platform event.

    Mirrors the fields the EventService extracts from an AdapterResult, so it can be
    used directly by the API layer (spec §12) as an explicit contract.
    """

    adapter: Optional[str] = Field(None, description="Adapter type that produced the event")
    account_ref: Optional[str] = Field(None, description="Adapter-side account reference")
    request_id: Optional[str] = None
    raw_ref: Optional[str] = Field(None, description="Adapter-side raw reference (e.g. cursor)")
    observed_at: Optional[datetime] = None
    event_type: Optional[str] = Field(None, description="Event category, e.g. MESSAGE/ORDER/ITEM")
    platform_event_id: Optional[str] = Field(None, description="Stable platform event id (dedup priority 1)")
    conversation_id: Optional[str] = None
    item_id: Optional[str] = None
    order_id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict, description="Raw event payload (jsonb)")


class RawEventRead(BaseModel):
    """Read model for a persisted raw platform event."""

    id: str
    account_id: str
    adapter_instance_id: Optional[str] = None
    platform_event_id: Optional[str] = None
    event_type: str
    conversation_id: Optional[str] = None
    item_id: Optional[str] = None
    order_id: Optional[str] = None
    payload_hash: str
    parser_version: Optional[str] = None
    status: str
    retry_count: int
    received_at: datetime
    processed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class EventTransition(BaseModel):
    """Manual / handler-driven event state transition (e.g. ignore, dead-letter)."""

    to_status: str = Field(..., description="Target EventStatus")
    reason: Optional[str] = None
