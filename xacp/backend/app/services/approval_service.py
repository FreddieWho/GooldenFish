"""Approval service (spec §9.14, §11.22, §12.11, §16.4).

Approvals carry an explicit expiry and scope. R4/R5 endpoints require stronger
authentication; the service enforces the `strong_auth_verified` flag.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import ActorType, ApprovalStatus, RiskClass
from app.core.result import ConflictError, ForbiddenError, NotFoundError
from app.core.state_machine import APPROVAL_STATUS_MACHINE
from app.models.approval import ApprovalRequest
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# spec §12.11: R4/R5 approvals require re-auth (password or TOTP)
STRONG_AUTH_RISK_CLASSES = {RiskClass.R4.value, RiskClass.R5.value}


class ApprovalService(BaseService):
    """Create and decide human approval requests."""

    async def create(
        self,
        request_type: str,
        risk_class: str,
        *,
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
        requested_by: Optional[str] = None,
        requested_action: Optional[dict[str, Any]] = None,
        evidence_refs: Optional[list[str]] = None,
        required_approvals: int = 1,
        ttl_seconds: int = 3600,
    ) -> ApprovalRequest:
        now = _utcnow()
        req = ApprovalRequest(
            id=gen_ulid(),
            request_type=request_type,
            risk_class=risk_class,
            resource_type=resource_type,
            resource_id=resource_id,
            requested_by=requested_by,
            requested_action_jsonb=requested_action,
            evidence_refs_jsonb=evidence_refs,
            status=ApprovalStatus.PENDING.value,
            required_approvals=max(1, required_approvals),
            expires_at=now + timedelta(seconds=ttl_seconds),
            approved_by_jsonb=[],
            created_at=now,
        )
        self.db.add(req)
        await self.db.flush()
        await self.audit(
            "approval.requested",
            actor_type=ActorType.SYSTEM.value,
            actor_id=requested_by,
            resource_type="approval_request",
            resource_id=req.id,
            input_data={"request_type": request_type, "risk_class": risk_class},
        )
        return req

    async def get(self, approval_id: str) -> Optional[ApprovalRequest]:
        res = await self.db.execute(
            select(ApprovalRequest).where(ApprovalRequest.id == approval_id)
        )
        return res.scalar_one_or_none()

    async def list(
        self,
        *,
        status: Optional[str] = None,
        risk_class: Optional[str] = None,
        resource_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[ApprovalRequest]:
        conds = []
        if status:
            conds.append(ApprovalRequest.status == status)
        if risk_class:
            conds.append(ApprovalRequest.risk_class == risk_class)
        if resource_id:
            conds.append(ApprovalRequest.resource_id == resource_id)
        stmt = (
            select(ApprovalRequest)
            .where(*conds)
            .order_by(ApprovalRequest.created_at.desc())
            .limit(limit)
        )
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def approve(
        self,
        approval_id: str,
        actor_id: str,
        *,
        reason: Optional[str] = None,
        strong_auth_verified: bool = False,
        now: Optional[datetime] = None,
    ) -> ApprovalRequest:
        req = await self._require(approval_id)
        now = now or _utcnow()
        self._check_not_expired(req, now)
        self._check_strong_auth(req, strong_auth_verified)

        approvers: list[str] = list(req.approved_by_jsonb or [])
        if actor_id in approvers:
            raise ConflictError("approver has already approved this request")
        if actor_id == req.requested_by and req.required_approvals > 1:
            # separation of duties for dual approval
            raise ForbiddenError("requester cannot be one of the dual approvers")
        approvers.append(actor_id)
        req.approved_by_jsonb = approvers

        if len(approvers) >= req.required_approvals:
            APPROVAL_STATUS_MACHINE.validate(req.status, ApprovalStatus.APPROVED.value)
            req.status = ApprovalStatus.APPROVED.value
            req.decided_at = now
            req.decision_reason = reason
        await self.db.flush()
        await self.audit(
            "approval.approved",
            actor_type=ActorType.USER.value,
            actor_id=actor_id,
            resource_type="approval_request",
            resource_id=req.id,
            output_data={"status": req.status, "approvers": approvers},
        )
        return req

    async def reject(
        self,
        approval_id: str,
        actor_id: str,
        *,
        reason: Optional[str] = None,
        strong_auth_verified: bool = False,
        now: Optional[datetime] = None,
    ) -> ApprovalRequest:
        req = await self._require(approval_id)
        now = now or _utcnow()
        self._check_not_expired(req, now)
        self._check_strong_auth(req, strong_auth_verified)
        APPROVAL_STATUS_MACHINE.validate(req.status, ApprovalStatus.REJECTED.value)
        req.status = ApprovalStatus.REJECTED.value
        req.rejected_by = actor_id
        req.decision_reason = reason
        req.decided_at = now
        await self.db.flush()
        await self.audit(
            "approval.rejected",
            actor_type=ActorType.USER.value,
            actor_id=actor_id,
            resource_type="approval_request",
            resource_id=req.id,
            output_data={"reason": reason},
            result="REJECTED",
        )
        return req

    async def revoke(
        self, approval_id: str, actor_id: str, *, reason: Optional[str] = None
    ) -> ApprovalRequest:
        """Revoke a pending or already granted approval (spec §12.11)."""
        req = await self._require(approval_id)
        APPROVAL_STATUS_MACHINE.validate(req.status, ApprovalStatus.REVOKED.value)
        req.status = ApprovalStatus.REVOKED.value
        req.decision_reason = reason
        req.decided_at = _utcnow()
        await self.db.flush()
        await self.audit(
            "approval.revoked",
            actor_type=ActorType.USER.value,
            actor_id=actor_id,
            resource_type="approval_request",
            resource_id=req.id,
        )
        return req

    async def is_granted(self, approval_id: str, now: Optional[datetime] = None) -> bool:
        """True only if APPROVED and not expired — checked again at execution."""
        req = await self.get(approval_id)
        if req is None:
            return False
        now = now or _utcnow()
        if req.status != ApprovalStatus.APPROVED.value:
            return False
        return not self._expired(req, now)

    async def expire_due(self, now: Optional[datetime] = None) -> int:
        """Sweep pending approvals past their expiry."""
        now = now or _utcnow()
        res = await self.db.execute(
            select(ApprovalRequest).where(ApprovalRequest.status == ApprovalStatus.PENDING.value)
        )
        count = 0
        for req in res.scalars().all():
            if self._expired(req, now):
                req.status = ApprovalStatus.EXPIRED.value
                req.decided_at = now
                count += 1
        await self.db.flush()
        return count

    # --- internal ---
    @staticmethod
    def _expired(req: ApprovalRequest, now: datetime) -> bool:
        if req.expires_at is None:
            return False
        exp = req.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return exp <= now

    def _check_not_expired(self, req: ApprovalRequest, now: datetime) -> None:
        if self._expired(req, now):
            req.status = ApprovalStatus.EXPIRED.value
            raise ForbiddenError("approval request has expired")

    @staticmethod
    def _check_strong_auth(req: ApprovalRequest, verified: bool) -> None:
        if req.risk_class in STRONG_AUTH_RISK_CLASSES and not verified:
            raise ForbiddenError(
                f"{req.risk_class} approvals require re-authentication (password or TOTP)"
            )

    async def _require(self, approval_id: str) -> ApprovalRequest:
        req = await self.get(approval_id)
        if req is None:
            raise NotFoundError("approval request", approval_id)
        return req
