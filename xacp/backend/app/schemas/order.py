"""Pydantic schemas for order state management (spec §9.x, §11.x)."""

from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel, Field


class OrderCreate(BaseModel):
    """Create an order (mirror of a platform order discovery)."""

    platform_order_id: Optional[str] = None
    platform_item_id: Optional[str] = None
    buyer_platform_id: Optional[str] = None
    amount: Optional[float] = None
    currency: str = "CNY"
    platform_state: Optional[str] = None
    raw_snapshot: Optional[dict] = None


class OrderRefund(BaseModel):
    """Refund request control."""

    reason: Optional[str] = None
    force: bool = False
    automated: bool = False


class OrderConfirmDelivery(BaseModel):
    """Confirm-delivery control."""

    force: bool = False
    automated: bool = False


class OrderCancel(BaseModel):
    """Cancel control."""

    force: bool = False
    reason: Optional[str] = None


class OrderRead(BaseModel):
    """Read model for an order."""

    id: str
    account_id: str
    platform_order_id: Optional[str] = None
    platform_item_id: Optional[str] = None
    buyer_platform_id: Optional[str] = None
    state: str
    platform_state: Optional[str] = None
    amount: Optional[float] = None
    currency: str
    paid_at: Optional[datetime] = None
    fulfilled_at: Optional[datetime] = None
    refund_state: Optional[str] = None
    last_synced_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
