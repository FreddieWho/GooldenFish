"""Schemas for the outbox / task-execution domain (spec §15)."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class OutboxEnqueue(BaseModel):
    action_type: str = Field(..., description="SEND_MESSAGE | PUBLISH_ITEM | DELIVER | ...")
    account_id: str
    resource_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    run_at: Optional[datetime] = None


class OutboxRead(BaseModel):
    id: str
    account_id: str
    action_type: str
    resource_id: Optional[str]
    idempotency_key: str
    state: str
    attempt_count: int
    next_attempt_at: Optional[datetime]
    last_error: Optional[str]
    completed_at: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}
