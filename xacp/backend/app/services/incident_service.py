"""Incident / exception-center service (spec §10.9, §9.11)."""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import ActorType, CircuitScope, IncidentSeverity, IncidentStatus
from app.core.state_machine import INCIDENT_STATUS_MACHINE, InvalidTransitionError
from app.models.incident import Incident
from app.services.base import BaseService
from app.services.circuit_service import CircuitService


def _utcdnow() -> datetime:
    return datetime.now(timezone.utc)


# severities that must pause account automation on creation
_AUTOMATION_BLOCKING = {IncidentSeverity.P0.value, IncidentSeverity.P1.value}


class IncidentService(BaseService):
    """Track and manage exceptions (incidents) raised by the control plane."""

    async def create(
        self,
        severity: str,
        incident_type: str,
        title: str,
        *,
        account_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        order_id: Optional[str] = None,
        item_id: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
        created_by: Optional[str] = None,
    ) -> Incident:
        inc = Incident(
            id=gen_ulid(),
            severity=severity,
            type=incident_type,
            title=title,
            account_id=account_id,
            conversation_id=conversation_id,
            order_id=order_id,
            item_id=item_id,
            details_jsonb=details,
            status=IncidentStatus.OPEN.value,
        )
        self.db.add(inc)
        await self.db.flush()
        # P0/P1 incidents auto-pause account automation
        if severity in _AUTOMATION_BLOCKING and account_id:
            await CircuitService(self.db).open(
                CircuitScope.ACCOUNT.value,
                scope_id=account_id,
                reason=f"incident {severity}: {incident_type}",
                opened_by=created_by,
            )
            await self.audit(
                "incident.auto_pause_automation",
                actor_type=ActorType.SYSTEM.value,
                actor_id=created_by,
                resource_type="account",
                resource_id=account_id,
                input_data={"severity": severity, "incident_type": incident_type},
                result="SUCCESS",
            )
        return inc

    async def get(self, incident_id: str) -> Optional[Incident]:
        stmt = select(Incident).where(Incident.id == incident_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list(
        self,
        *,
        severity: Optional[str] = None,
        status: Optional[str] = None,
        account_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[Incident]:
        conds = []
        if severity:
            conds.append(Incident.severity == severity)
        if status:
            conds.append(Incident.status == status)
        if account_id:
            conds.append(Incident.account_id == account_id)
        stmt = select(Incident).where(*conds).order_by(Incident.created_at.desc()).limit(limit)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def acknowledge(self, incident_id: str, by: Optional[str] = None) -> Incident:
        inc = await self._require(incident_id)
        self._transition(inc, IncidentStatus.ACKNOWLEDGED.value)
        inc.acknowledged_at = _utcdnow()
        await self.db.flush()
        return inc

    async def assign(self, incident_id: str, assignee: str) -> Incident:
        inc = await self._require(incident_id)
        self._transition(inc, IncidentStatus.ASSIGNED.value)
        inc.assigned_to = assignee
        await self.db.flush()
        return inc

    async def resolve(self, incident_id: str, resolution: str, by: Optional[str] = None) -> Incident:
        inc = await self._require(incident_id)
        self._transition(inc, IncidentStatus.RESOLVED.value)
        inc.resolved_at = _utcdnow()
        inc.details_jsonb = {**(inc.details_jsonb or {}), "resolution": resolution, "resolved_by": by}
        await self.db.flush()
        return inc

    async def close(self, incident_id: str, by: Optional[str] = None) -> Incident:
        inc = await self._require(incident_id)
        self._transition(inc, IncidentStatus.CLOSED.value)
        # closing an automation-blocking incident re-enables writes for the account
        if inc.severity in _AUTOMATION_BLOCKING and inc.account_id:
            await CircuitService(self.db).close(
                CircuitScope.ACCOUNT.value, scope_id=inc.account_id, closed_by=by
            )
        await self.db.flush()
        return inc

    async def reopen(self, incident_id: str, by: Optional[str] = None) -> Incident:
        inc = await self._require(incident_id)
        self._transition(inc, IncidentStatus.REOPENED.value)
        if inc.severity in _AUTOMATION_BLOCKING and inc.account_id:
            await CircuitService(self.db).open(
                CircuitScope.ACCOUNT.value,
                scope_id=inc.account_id,
                reason=f"incident reopened: {inc.type}",
                opened_by=by,
            )
        await self.db.flush()
        return inc

    # --- internal ---
    async def _require(self, incident_id: str) -> Incident:
        inc = await self.get(incident_id)
        if inc is None:
            raise NotFoundError(f"incident {incident_id} not found")
        return inc

    def _transition(self, inc: Incident, new_state: str) -> None:
        INCIDENT_STATUS_MACHINE.validate(inc.status, new_state)
        inc.status = new_state


# local import to avoid circular import at module load
from app.core.result import NotFoundError  # noqa: E402
