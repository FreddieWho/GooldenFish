"""Pydantic schemas for test fulfillment (spec §9.8)."""

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class FulfillmentReserve(BaseModel):
    """Reserve a test delivery for an order (content + version)."""

    fulfillment_version: int = 1
    content: Dict[str, Any] = Field(default_factory=dict)
    content_type: str = "TEXT"


class FulfillmentRead(BaseModel):
    id: str
    order_id: str
    fulfillment_version: int
    state: str
    attempt_count: int
    platform_message_id: Optional[str] = None
    reserved_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    confirmed_at: Optional[datetime] = None
    last_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
