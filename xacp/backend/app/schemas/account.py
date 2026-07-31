"""Pydantic schemas for account management (spec §9.1, §12.1)."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class AccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    platform_user_id: Optional[str] = None
    adapter_type: str = Field(..., min_length=1, max_length=50)
    adapter_account_ref: Optional[str] = None
    automation_enabled: bool = False
    browser_profile_path: Optional[str] = None


class AccountUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=100)
    platform_user_id: Optional[str] = None
    automation_enabled: Optional[bool] = None
    browser_profile_path: Optional[str] = None


class AccountRead(BaseModel):
    id: str
    name: str
    platform_user_id: Optional[str] = None
    adapter_type: str
    adapter_account_ref: Optional[str] = None
    status: str
    automation_enabled: bool
    write_enabled: bool
    browser_profile_path: Optional[str] = None
    last_health_at: Optional[datetime] = None
    last_event_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CookieImport(BaseModel):
    cookie_value: str = Field(..., min_length=1)
    expires_at: Optional[datetime] = None


class CircuitControl(BaseModel):
    capability: Optional[str] = None
    reason: Optional[str] = None
    evidence: Optional[dict] = None
