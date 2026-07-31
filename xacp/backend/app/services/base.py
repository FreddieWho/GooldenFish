"""Base service: holds DB session and provides shared helpers (audit, etc.)."""

from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import gen_ulid
from app.core.constants import ActorType
from app.core.logging import get_logger
from app.models.audit import AuditLog

logger = get_logger("xacp.service")


class BaseService:
    """Base class for all application services."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def audit(
        self,
        action: str,
        actor_type: str = ActorType.SYSTEM.value,
        actor_id: Optional[str] = None,
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
        input_data: Optional[dict] = None,
        output_data: Optional[dict] = None,
        result: str = "SUCCESS",
        request_id: Optional[str] = None,
        trace_id: Optional[str] = None,
    ) -> AuditLog:
        """Append an immutable audit record."""
        rec = AuditLog(
            id=gen_ulid(),
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            input_jsonb=input_data,
            output_jsonb=output_data,
            result=result,
            request_id=request_id,
            trace_id=trace_id,
        )
        self.db.add(rec)
        await self.db.flush()
        return rec
