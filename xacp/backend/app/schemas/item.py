"""Pydantic schemas for item automation (spec §9.4, §11.8, §12.2)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ItemCreate(BaseModel):
    """Create a (typically test) item draft from the control plane."""

    local_name: Optional[str] = Field(None, max_length=200)
    title: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = Field(None, max_length=4000)
    price: float = Field(..., gt=0)
    is_test_item: bool = False
    platform_item_id: Optional[str] = None


class ItemUpdate(BaseModel):
    """Editable item fields (title / description / price)."""

    title: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = Field(None, max_length=4000)
    price: Optional[float] = Field(None, gt=0)


class ItemPublish(BaseModel):
    """Publish control: human approval gate, dry-run, automation flag, emergency force."""

    approved: bool = False
    dry_run: bool = False
    automated: bool = False
    force: bool = False


class ItemRead(BaseModel):
    """Read model for an item."""

    id: str
    account_id: str
    platform_item_id: Optional[str] = None
    local_name: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    status: str
    is_test_item: bool
    last_synced_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RiskScanResult(BaseModel):
    """Result of a pre-publish risk scan."""

    passed: bool
    issues: List[str] = Field(default_factory=list)
