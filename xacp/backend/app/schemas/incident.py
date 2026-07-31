"""Schemas for the incident / exception-center domain (spec §10.9, §9.11)."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class IncidentCreate(BaseModel):
    severity: str = Field(..., description="P0|P1|P2|P3")
    type: str
    title: str
    account_id: Optional[str] = None
    conversation_id: Optional[str] = None
    order_id: Optional[str] = None
    item_id: Optional[str] = None
    details: Optional[dict[str, Any]] = None


class IncidentUpdate(BaseModel):
    assignee: Optional[str] = None
    resolution: Optional[str] = None


class IncidentRead(BaseModel):
    id: str
    severity: str
    type: str
    status: str
    title: str
    account_id: Optional[str]
    conversation_id: Optional[str]
    order_id: Optional[str]
    item_id: Optional[str]
    assigned_to: Optional[str]
    acknowledged_at: Optional[datetime]
    resolved_at: Optional[datetime]
    details_jsonb: Optional[dict] = None

    model_config = {"from_attributes": True}
