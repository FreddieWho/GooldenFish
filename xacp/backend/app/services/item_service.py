"""Item automation service (spec §9.4, §11.8, §11.9, §12.2).

Covers: draft creation, listing (active/unpublished + test items), pre-publish risk
scan, publish / update / unpublish with the full ItemStatus state machine, exactly-once
write effects via deterministic idempotency keys, write-enabled + circuit + rate-limit
guards, the human-approval gate, and platform status sync.

The adapter round-trip is *simulated* as a synchronous success here; in production the
actual call is dispatched through the outbox / worker (spec §15). The ItemOperation
audit row is the source of truth for exactly-once delivery.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select, func

from app.core.base import gen_ulid
from app.core.constants import ActorType, CircuitScope, ItemStatus
from app.core.idempotency import item_op_key
from app.core.result import (
    CircuitOpenError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)
from app.core.state_machine import ITEM_STATE_MACHINE, InvalidTransitionError
from app.models.account import XianyuAccount
from app.models.item import Item, ItemOperation
from app.schemas.item import ItemCreate, ItemUpdate
from app.services.base import BaseService
from app.services.circuit_service import CircuitService

# MVP write limits (spec §9.4): 1/min, 20/day per account.
DEFAULT_PER_MINUTE_LIMIT = 1
DEFAULT_PER_DAY_LIMIT = 20

# Best-effort mapping of platform status strings to local ItemStatus during sync.
_PLATFORM_STATUS_MAP = {
    "on_sale": ItemStatus.PUBLISHED.value,
    "PUBLISHED": ItemStatus.PUBLISHED.value,
    "off_shelf": ItemStatus.UNPUBLISHED.value,
    "UNPUBLISHED": ItemStatus.UNPUBLISHED.value,
    "draft": ItemStatus.DRAFT.value,
    "DRAFT": ItemStatus.DRAFT.value,
}


class ItemService(BaseService):
    """Manage Xianyu items: drafts, publish/update/unpublish, sync, risk scan."""

    def __init__(
        self,
        db,
        circuit: Optional[CircuitService] = None,
        per_minute_limit: int = DEFAULT_PER_MINUTE_LIMIT,
        per_day_limit: int = DEFAULT_PER_DAY_LIMIT,
    ):
        super().__init__(db)
        self.circuit = circuit or CircuitService(db)
        self.per_minute_limit = per_minute_limit
        self.per_day_limit = per_day_limit

    # --- Reads / drafts ---

    async def get(self, item_id: str) -> Optional[Item]:
        stmt = select(Item).where(Item.id == item_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_account(
        self, account_id: str, status: Optional[str] = None, include_test: bool = True
    ) -> list[Item]:
        stmt = select(Item).where(Item.account_id == account_id)
        if status:
            stmt = stmt.where(Item.status == status)
        if not include_test:
            stmt = stmt.where(Item.is_test_item.is_(False))
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def create_draft(
        self, account_id: str, data: ItemCreate, actor_id: Optional[str] = None, is_test_item: bool = True
    ) -> Item:
        await self._get_account(account_id)  # 404 if account missing
        item = Item(
            id=gen_ulid(),
            account_id=account_id,
            local_name=data.local_name,
            title=data.title,
            description=data.description,
            price=data.price,
            platform_item_id=data.platform_item_id,
            status=ItemStatus.DRAFT.value,
            is_test_item=is_test_item,
        )
        self.db.add(item)
        await self.db.flush()
        await self.audit(
            action="ITEM_CREATE_DRAFT",
            actor_id=actor_id,
            resource_type="items",
            resource_id=item.id,
            input_data=data.model_dump(),
            result="SUCCESS",
        )
        return item

    # --- Risk scan ---

    def risk_scan(self, item: Item) -> Dict[str, Any]:
        """Pre-publish risk scan (spec §9.4). Extend with real rules later."""
        issues: list[str] = []
        if not item.title or not item.title.strip():
            issues.append("missing_title")
        if item.price is None or item.price <= 0:
            issues.append("invalid_price")
        if item.description and len(item.description) > 4000:
            issues.append("description_too_long")
        return {"passed": not issues, "issues": issues}

    # --- Publish ---

    async def publish(
        self,
        item_id: str,
        actor_id: Optional[str] = None,
        *,
        approved: bool = False,
        dry_run: bool = False,
        automated: bool = False,
        force: bool = False,
    ) -> Any:
        item = await self.get(item_id)
        if item is None:
            raise NotFoundError("item", item_id)
        account = await self._get_account(item.account_id)

        # 1) writes must be enabled on the account
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        # 2) circuit breaker (account + capability)
        if not force and await self.circuit.is_open(CircuitScope.ACCOUNT.value, account.id, "ITEM_PUBLISH"):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, "ITEM_PUBLISH")
        # 3) automation may only touch explicitly-allowed test items
        if automated and not item.is_test_item:
            raise ForbiddenError("automated writes are only allowed on test items")
        # 4) human-approval gate for non-test items (spec §9.4 MVP)
        if not item.is_test_item and not approved:
            raise ForbiddenError("first publish of a non-test item requires human approval")

        # 5) risk scan before any write effect
        scan = self.risk_scan(item)
        if not scan["passed"]:
            if dry_run:
                return {"dry_run": True, "item": item, "risk": scan, "would_block": True}
            await self._advance(item, ItemStatus.RISK_BLOCKED.value, "ITEM_RISK_BLOCK", actor_id,
                                reason="; ".join(scan["issues"]))
            await self._record_op(item, "PUBLISH", item_op_key(account.id, item.id, "PUBLISH"),
                                  request={"approved": approved, "automated": automated},
                                  initiated_by=actor_id, status="FAILED", response={"risk": scan})
            return item
        if dry_run:
            return {"dry_run": True, "item": item, "risk": scan, "would_publish": True}

        # 6) exactly-once: same logical publish must not double-deliver
        idem = item_op_key(account.id, item.id, "PUBLISH")
        existing = await self._find_op(item.id, idem)
        if existing is not None and existing.status == "SUCCEEDED":
            return item

        # 7) rate limit (count prior successful writes)
        if not force:
            await self._check_rate_limit(account.id)

        # 8) transition DRAFT/READY/UNPUBLISHED -> PUBLISHING -> PUBLISHED (simulated adapter success)
        await self._advance(item, ItemStatus.PUBLISHING.value, "ITEM_PUBLISH", actor_id)
        op = await self._record_op(item, "PUBLISH", idem, request={"approved": approved, "automated": automated},
                                   initiated_by=actor_id)
        platform_item_id = item.platform_item_id or f"sim_{item.id}"
        item.platform_item_id = platform_item_id
        await self._advance(item, ItemStatus.PUBLISHED.value, "ITEM_PUBLISHED", actor_id)
        await self._complete_op(op, response={"platform_item_id": platform_item_id}, success=True)
        return item

    # --- Update ---

    async def update(
        self,
        item_id: str,
        data: ItemUpdate,
        actor_id: Optional[str] = None,
        *,
        automated: bool = False,
        force: bool = False,
    ) -> Item:
        item = await self.get(item_id)
        if item is None:
            raise NotFoundError("item", item_id)
        account = await self._get_account(item.account_id)
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if not force and await self.circuit.is_open(CircuitScope.ACCOUNT.value, account.id, "ITEM_UPDATE"):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, "ITEM_UPDATE")
        if automated and not item.is_test_item:
            raise ForbiddenError("automated writes are only allowed on test items")

        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return item

        if item.status == ItemStatus.PUBLISHED.value:
            # published items go through the UPDATING flow (reflects on platform)
            if not force:
                await self._check_rate_limit(account.id)
            # content-based nonce => identical re-submit is idempotent, new edits proceed
            nonce = "|".join(f"{k}={v}" for k, v in sorted(changes.items()))
            idem = item_op_key(account.id, item.id, "UPDATE", nonce)
            existing = await self._find_op(item.id, idem)
            if existing is not None and existing.status == "SUCCEEDED":
                for f, v in changes.items():
                    setattr(item, f, v)
                await self.db.flush()
                return item
            await self._advance(item, ItemStatus.UPDATING.value, "ITEM_UPDATE", actor_id)
            op = await self._record_op(item, "UPDATE", idem, request=changes, initiated_by=actor_id)
            for f, v in changes.items():
                setattr(item, f, v)
            await self._advance(item, ItemStatus.PUBLISHED.value, "ITEM_UPDATED", actor_id)
            await self._complete_op(op, response={"updated": list(changes)}, success=True)
        else:
            # drafts / ready items: just edit fields, no platform round-trip
            for f, v in changes.items():
                setattr(item, f, v)
            await self.db.flush()
            await self.audit(
                action="ITEM_EDIT",
                actor_id=actor_id,
                resource_type="items",
                resource_id=item.id,
                input_data=changes,
                result="SUCCESS",
            )
        return item

    # --- Unpublish ---

    async def unpublish(
        self,
        item_id: str,
        actor_id: Optional[str] = None,
        *,
        automated: bool = False,
        force: bool = False,
    ) -> Item:
        item = await self.get(item_id)
        if item is None:
            raise NotFoundError("item", item_id)
        account = await self._get_account(item.account_id)
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if not force and await self.circuit.is_open(CircuitScope.ACCOUNT.value, account.id, "ITEM_UNPUBLISH"):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, "ITEM_UNPUBLISH")
        if automated and not item.is_test_item:
            raise ForbiddenError("automated writes are only allowed on test items")
        if item.status != ItemStatus.PUBLISHED.value:
            raise ValidationError(f"cannot unpublish item in state {item.status}")

        if not force:
            await self._check_rate_limit(account.id)
        idem = item_op_key(account.id, item.id, "UNPUBLISH")
        existing = await self._find_op(item.id, idem)
        if existing is not None and existing.status == "SUCCEEDED":
            return item
        await self._advance(item, ItemStatus.UNPUBLISHING.value, "ITEM_UNPUBLISH", actor_id)
        op = await self._record_op(item, "UNPUBLISH", idem, request={}, initiated_by=actor_id)
        await self._advance(item, ItemStatus.UNPUBLISHED.value, "ITEM_UNPUBLISHED", actor_id)
        await self._complete_op(op, response={"platform_item_id": item.platform_item_id}, success=True)
        return item

    # --- Sync platform status ---

    async def sync_status(
        self,
        item_id: str,
        platform_status: Optional[str] = None,
        platform_item_id: Optional[str] = None,
        snapshot: Optional[dict] = None,
        actor_id: Optional[str] = None,
    ) -> Item:
        item = await self.get(item_id)
        if item is None:
            raise NotFoundError("item", item_id)
        if platform_item_id:
            item.platform_item_id = platform_item_id
        if snapshot is not None:
            item.raw_snapshot_jsonb = snapshot
        item.last_synced_at = datetime.now(timezone.utc)

        # Best-effort reconcile: only apply if the state machine allows it.
        if platform_status and platform_status != item.status:
            mapped = _PLATFORM_STATUS_MAP.get(platform_status)
            if mapped and mapped != item.status:
                try:
                    await self._advance(item, mapped, "ITEM_SYNC", actor_id)
                except InvalidTransitionError:
                    pass  # leave local state; sync still records snapshot
        await self.audit(
            action="ITEM_SYNC",
            actor_id=actor_id,
            resource_type="items",
            resource_id=item.id,
            input_data={"platform_status": platform_status},
            result="SUCCESS",
        )
        return item

    # --- Internals ---

    async def _get_account(self, account_id: str) -> XianyuAccount:
        stmt = select(XianyuAccount).where(XianyuAccount.id == account_id)
        res = await self.db.execute(stmt)
        acct = res.scalar_one_or_none()
        if acct is None:
            raise NotFoundError("account", account_id)
        return acct

    async def _advance(self, item: Item, to_status: str, action: str, actor_id: Optional[str],
                       reason: Optional[str] = None) -> None:
        old = item.status
        ITEM_STATE_MACHINE.validate(old, to_status)
        item.status = to_status
        await self.db.flush()
        await self.audit(
            action=action,
            actor_id=actor_id,
            resource_type="items",
            resource_id=item.id,
            input_data={"from": old, "to": to_status, "reason": reason},
            result="SUCCESS",
        )

    async def _record_op(
        self, item: Item, op_type: str, idem_key: str, request: dict,
        initiated_by: Optional[str] = None, status: str = "PENDING", response: Optional[dict] = None,
    ) -> ItemOperation:
        op = ItemOperation(
            id=gen_ulid(),
            item_id=item.id,
            operation_type=op_type,
            idempotency_key=idem_key,
            request_jsonb=request,
            response_jsonb=response,
            status=status,
            initiated_by=initiated_by,
        )
        self.db.add(op)
        await self.db.flush()
        return op

    async def _complete_op(self, op: ItemOperation, response: Optional[dict] = None, success: bool = True) -> None:
        op.status = "SUCCEEDED" if success else "FAILED"
        op.response_jsonb = response
        op.completed_at = datetime.now(timezone.utc)
        await self.db.flush()

    async def _find_op(self, item_id: str, idem_key: str) -> Optional[ItemOperation]:
        stmt = select(ItemOperation).where(
            ItemOperation.item_id == item_id, ItemOperation.idempotency_key == idem_key
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def _count_recent_write_ops(self, account_id: str, since: datetime) -> int:
        stmt = (
            select(func.count(ItemOperation.id))
            .join(Item, ItemOperation.item_id == Item.id)
            .where(
                Item.account_id == account_id,
                ItemOperation.status == "SUCCEEDED",
                ItemOperation.completed_at >= since,
            )
        )
        res = await self.db.execute(stmt)
        return int(res.scalar_one() or 0)

    async def _check_rate_limit(self, account_id: str) -> None:
        now = datetime.now(timezone.utc)
        per_min = await self._count_recent_write_ops(account_id, now - timedelta(minutes=1))
        if per_min >= self.per_minute_limit:
            raise RateLimitError(
                f"per-minute write limit ({self.per_minute_limit}) exceeded",
                details={"window": "1m", "count": per_min},
            )
        per_day = await self._count_recent_write_ops(account_id, now - timedelta(days=1))
        if per_day >= self.per_day_limit:
            raise RateLimitError(
                f"per-day write limit ({self.per_day_limit}) exceeded",
                details={"window": "1d", "count": per_day},
            )
