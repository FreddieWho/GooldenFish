"""Schemas for the automation-policy & AI-decision domains (spec §9.9)."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class PolicyCreate(BaseModel):
    account_id: str
    policy: dict[str, Any]
    created_by: Optional[str] = None


class PolicyPublish(BaseModel):
    policy_id: str


class PolicyValidateResult(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)


class AIDecisionCreate(BaseModel):
    conversation_id: str
    model: Optional[str] = None
    prompt_version: Optional[str] = None
    policy_version: Optional[int] = None
    message_id: Optional[str] = None
    input_snapshot: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any]
    confidence: Optional[float] = None
    requires_human: bool = False
    action: Optional[str] = None
    status: str = "CREATED"


class AIDecisionRead(BaseModel):
    id: str
    conversation_id: str
    model: Optional[str]
    policy_version: Optional[int]
    confidence: Optional[float]
    requires_human: bool
    action: Optional[str]
    status: str

    model_config = {"from_attributes": True}
