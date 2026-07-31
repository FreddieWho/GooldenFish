"""Schemas for the Reliability Plane: reconciliation, alerting, fault injection.

Spec §9.11 (reconciliation & compensation), §17.3 (alert channels),
§18.7 (fault injection / chaos drills).
"""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


# === Reconciliation (§9.11) ===
class PlatformOrderSnapshot(BaseModel):
    """One platform-side order as seen by the adapter snapshot."""

    platform_order_id: str
    state: Optional[str] = None
    amount: Optional[float] = None


class ReconcileRequest(BaseModel):
    account_id: str
    platform_orders: list[PlatformOrderSnapshot] = Field(default_factory=list)


class ManualReconcileRequest(BaseModel):
    """Optional override for a single-order manual reconciliation."""

    platform_state: Optional[str] = None


class ReconciliationExceptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    exception_type: str
    entity_type: str
    entity_id: str
    local_state: Optional[str]
    platform_state: Optional[str]
    detail: Optional[str]
    resolved: bool
    detected_at: datetime
    resolved_at: Optional[datetime]


# === Alerts (§17.3) ===
class AlertDispatch(BaseModel):
    severity: str = "P2"
    title: str
    body: str = ""
    channels: Optional[list[str]] = None
    target: Optional[str] = None


class AlertRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    severity: str
    channel: str
    title: str
    body: str
    target: Optional[str]
    status: str
    error: Optional[str]
    created_at: datetime
    sent_at: Optional[datetime]


# === Fault injection (§18.7) ===
class FaultInject(BaseModel):
    fault_type: str
    target: Optional[str] = None
    scope: str = "GLOBAL"
    account_id: Optional[str] = None
    config: Optional[dict[str, Any]] = None
    ttl_seconds: int = 600


class FaultInjectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    fault_type: str
    target: Optional[str]
    scope: str
    account_id: Optional[str]
    active: bool
    config_jsonb: dict[str, Any]
    created_by: Optional[str]
    created_at: datetime
    expires_at: Optional[datetime]
    revoked_at: Optional[datetime]
