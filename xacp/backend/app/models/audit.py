"""Audit log model (append-only)."""

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, ULIDPrimaryKeyMixin
from app.core.constants import ActorType


class AuditLog(Base, ULIDPrimaryKeyMixin):
    """Append-only audit record for every operation."""

    __tablename__ = "audit_logs"

    actor_type: Mapped[str] = mapped_column(
        String(20), default=ActorType.SYSTEM.value, nullable=False, index=True
    )
    actor_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    resource_type: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)

    request_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    input_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    output_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    result: Mapped[str] = mapped_column(String(20), default="SUCCESS", nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
