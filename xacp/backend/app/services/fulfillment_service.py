"""Test fulfillment service (spec §9.8).

Manages test-content delivery for paid test orders: eligibility check (the 8
pre-delivery gates), idempotent reservation (fulfillment_key = account+order+
version, unique on (order_id, fulfillment_version)), send / confirm / retry with
the FULFILLMENT_STATE_MACHINE, and crash-recoverable exactly-once delivery.

The adapter round-trip is simulated as a synchronous success here (mirrors
ItemService); in production the actual send is dispatched through the outbox /
worker (spec §15). Duplicate delivery is prevented by the unique constraint plus
the "no prior CONFIRMED" eligibility gate.
"""

import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import CircuitScope, FulfillmentState, OrderState
from app.core.idempotency import fulfillment_key
from app.core.result import (
    CircuitOpenError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.security import encrypt_credential
from app.core.state_machine import FULFILLMENT_STATE_MACHINE, InvalidTransitionError
from app.models.account import XianyuAccount
from app.models.fulfillment import TestFulfillment
from app.models.item import Item
from app.models.order import Order
from app.schemas.fulfillment import FulfillmentReserve
from app.services.base import BaseService
from app.services.circuit_service import CircuitService

_CAP_FULFILLMENT = "ORDER_FULFILLMENT"

# Order states that count as "paid" for delivery eligibility.
_PAID_OK_STATES = {
    OrderState.PAID.value,
    OrderState.PENDING_FULFILLMENT.value,
    OrderState.FULFILLING.value,
    OrderState.FULFILLED.value,
    OrderState.COMPLETED.value,
}
# Order states that block delivery (refund / closed).
_BLOCK_STATES = {
    OrderState.REFUND_REQUESTED.value,
    OrderState.REFUNDING.value,
    OrderState.REFUNDED.value,
    OrderState.CANCELLED.value,
}


class FulfillmentService(BaseService):
    """Test delivery: reserve, send, confirm, retry (spec §9.8)."""

    def __init__(self, db, circuit: Optional[CircuitService] = None):
        super().__init__(db)
        self.circuit = circuit or CircuitService(db)

    # --- Reads ---

    async def get(self, fulfillment_id: str) -> Optional[TestFulfillment]:
        stmt = select(TestFulfillment).where(TestFulfillment.id == fulfillment_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def get_for_order(
        self, order_id: str, fulfillment_version: int = 1
    ) -> Optional[TestFulfillment]:
        stmt = select(TestFulfillment).where(
            TestFulfillment.order_id == order_id,
            TestFulfillment.fulfillment_version == fulfillment_version,
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_order(self, order_id: str) -> list[TestFulfillment]:
        stmt = select(TestFulfillment).where(TestFulfillment.order_id == order_id)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    # --- Reserve (eligibility + idempotent record) ---

    async def reserve(
        self,
        order_id: str,
        data: FulfillmentReserve,
        actor_id: Optional[str] = None,
    ) -> TestFulfillment:
        order = await self._require_order(order_id)
        account = await self._get_account(order.account_id)

        # idempotent: same (order, version) always maps to the same record
        existing = await self.get_for_order(order.id, data.fulfillment_version)
        if existing is not None:
            return existing

        eligibility = await self._check_eligibility(order, account, data)
        if not eligibility["ok"]:
            # spec §9.8 + §13: duplicate delivery attempts are explicitly blocked
            if "already_fulfilled" in eligibility["issues"]:
                await self.audit(
                    action="DUPLICATE_FULFILLMENT_BLOCKED",
                    actor_id=actor_id,
                    resource_type="orders",
                    resource_id=order.id,
                    input_data={"version": data.fulfillment_version},
                    result="BLOCKED",
                )
            raise ForbiddenError(
                "fulfillment not eligible", details={"issues": eligibility["issues"]}
            )

        fulfillment = TestFulfillment(
            id=gen_ulid(),
            order_id=order.id,
            fulfillment_version=data.fulfillment_version,
            idempotency_key=fulfillment_key(account.id, order.id, data.fulfillment_version),
            content_type=data.content_type,
            content_encrypted=encrypt_credential(json.dumps(data.content, ensure_ascii=False)),
            state=FulfillmentState.RESERVED.value,
            attempt_count=0,
            reserved_at=datetime.now(timezone.utc),
        )
        self.db.add(fulfillment)
        await self.db.flush()
        await self.audit(
            action="FULFILLMENT_RESERVED",
            actor_id=actor_id,
            resource_type="test_fulfillments",
            resource_id=fulfillment.id,
            input_data={"order_id": order.id, "version": data.fulfillment_version},
            result="SUCCESS",
        )
        return fulfillment

    # --- Send (platform write: guards + idempotency) ---

    async def send(
        self, order_id: str, fulfillment_version: int = 1, actor_id: Optional[str] = None
    ) -> TestFulfillment:
        fulfillment = await self._require_fulfillment(order_id, fulfillment_version)
        account = await self._get_account((await self._require_order(order_id)).account_id)

        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if await self.circuit.is_open(CircuitScope.ACCOUNT.value, account.id, _CAP_FULFILLMENT):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, _CAP_FULFILLMENT)

        # idempotent: already sent/confirmed => no-op
        if fulfillment.state in (FulfillmentState.SENT.value, FulfillmentState.CONFIRMED.value):
            return fulfillment
        if fulfillment.state not in (
            FulfillmentState.RESERVED.value,
            FulfillmentState.FAILED_RETRYABLE.value,
        ):
            raise ValidationError(f"cannot send fulfillment in state {fulfillment.state}")

        fulfillment.attempt_count += 1
        await self._advance(fulfillment, FulfillmentState.SENDING.value, "FULFILLMENT_SENDING", actor_id)
        # simulated adapter send_message -> platform message id
        platform_message_id = fulfillment.platform_message_id or f"sim_{fulfillment.id}"
        fulfillment.platform_message_id = platform_message_id
        fulfillment.sent_at = datetime.now(timezone.utc)
        fulfillment.last_error = None
        await self._advance(fulfillment, FulfillmentState.SENT.value, "FULFILLMENT_SENT", actor_id)
        return fulfillment

    # --- Confirm (record platform send result) ---

    async def confirm(
        self, order_id: str, fulfillment_version: int = 1, actor_id: Optional[str] = None
    ) -> TestFulfillment:
        fulfillment = await self._require_fulfillment(order_id, fulfillment_version)
        if fulfillment.state == FulfillmentState.CONFIRMED.value:
            return fulfillment
        await self._advance(fulfillment, FulfillmentState.CONFIRMED.value, "FULFILLMENT_CONFIRMED", actor_id)
        fulfillment.confirmed_at = datetime.now(timezone.utc)
        await self.db.flush()
        return fulfillment

    # --- Retry / fail / block (recovery + simulation hooks) ---

    async def retry(
        self, order_id: str, fulfillment_version: int = 1, actor_id: Optional[str] = None
    ) -> TestFulfillment:
        fulfillment = await self._require_fulfillment(order_id, fulfillment_version)
        if fulfillment.state != FulfillmentState.FAILED_RETRYABLE.value:
            raise ValidationError(f"retry requires FAILED_RETRYABLE, current {fulfillment.state}")
        return await self.send(order_id, fulfillment_version, actor_id)

    async def fail(
        self,
        order_id: str,
        fulfillment_version: int = 1,
        reason: Optional[str] = None,
        *,
        retryable: bool = True,
        actor_id: Optional[str] = None,
    ) -> TestFulfillment:
        """Mark a SENDING fulfillment as failed (used by worker on adapter failure)."""
        fulfillment = await self._require_fulfillment(order_id, fulfillment_version)
        if fulfillment.state != FulfillmentState.SENDING.value:
            raise ValidationError(f"fail requires SENDING, current {fulfillment.state}")
        target = (
            FulfillmentState.FAILED_RETRYABLE.value if retryable else FulfillmentState.FAILED_FINAL.value
        )
        fulfillment.last_error = reason
        await self._advance(fulfillment, target, "FULFILLMENT_FAILED", actor_id, reason=reason)
        return fulfillment

    async def block(
        self,
        order_id: str,
        fulfillment_version: int = 1,
        reason: Optional[str] = None,
        actor_id: Optional[str] = None,
    ) -> TestFulfillment:
        fulfillment = await self._require_fulfillment(order_id, fulfillment_version)
        await self._advance(fulfillment, FulfillmentState.BLOCKED.value, "FULFILLMENT_BLOCKED", actor_id, reason=reason)
        return fulfillment

    # --- Eligibility (spec §9.8 发货前检查, 8 gates) ---

    async def _check_eligibility(
        self, order: Order, account: XianyuAccount, data: FulfillmentReserve
    ) -> dict:
        issues: list[str] = []
        # 1 account allows writes
        if not account.write_enabled:
            issues.append("account_writes_disabled")
        # 2 order re-confirmed paid (MVP: trust local paid_at)
        if order.paid_at is None or order.state not in _PAID_OK_STATES:
            issues.append("order_not_paid")
        # 3 item belongs to test whitelist
        item = await self._get_item(order.account_id, order.platform_item_id)
        if item is None:
            issues.append("item_not_found")
        elif not item.is_test_item:
            issues.append("item_not_test_whitelisted")
        # 4 buyer/item/order binding consistent
        if not order.buyer_platform_id:
            issues.append("buyer_not_bound")
        if item is not None and order.platform_item_id and item.platform_item_id != order.platform_item_id:
            issues.append("binding_mismatch")
        # 5 not in refund / closed
        if order.state in _BLOCK_STATES:
            issues.append("order_in_refund_or_closed")
        # 6 no prior successful delivery
        if await self._has_confirmed(order.id):
            issues.append("already_fulfilled")
        # 7 test content available
        if not data.content:
            issues.append("content_unavailable")
        # 8 risk circuit not open
        if await self.circuit.is_open(CircuitScope.ACCOUNT.value, account.id, _CAP_FULFILLMENT):
            issues.append("circuit_open")
        return {"ok": not issues, "issues": issues, "item": item}

    # --- Internals ---

    async def _require_order(self, order_id: str) -> Order:
        stmt = select(Order).where(Order.id == order_id)
        res = await self.db.execute(stmt)
        order = res.scalar_one_or_none()
        if order is None:
            raise NotFoundError("order", order_id)
        return order

    async def _require_fulfillment(self, order_id: str, version: int) -> TestFulfillment:
        f = await self.get_for_order(order_id, version)
        if f is None:
            raise NotFoundError("test_fulfillment", f"{order_id}:v{version}")
        return f

    async def _get_account(self, account_id: str) -> XianyuAccount:
        stmt = select(XianyuAccount).where(XianyuAccount.id == account_id)
        res = await self.db.execute(stmt)
        acct = res.scalar_one_or_none()
        if acct is None:
            raise NotFoundError("account", account_id)
        return acct

    async def _get_item(self, account_id: str, platform_item_id: Optional[str]) -> Optional[Item]:
        if not platform_item_id:
            return None
        stmt = select(Item).where(
            Item.account_id == account_id, Item.platform_item_id == platform_item_id
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def _has_confirmed(self, order_id: str) -> bool:
        stmt = select(TestFulfillment.id).where(
            TestFulfillment.order_id == order_id,
            TestFulfillment.state == FulfillmentState.CONFIRMED.value,
        )
        res = await self.db.execute(stmt)
        return res.first() is not None

    async def _advance(
        self,
        fulfillment: TestFulfillment,
        to_state: str,
        action: str,
        actor_id: Optional[str],
        reason: Optional[str] = None,
    ) -> None:
        old = fulfillment.state
        FULFILLMENT_STATE_MACHINE.validate(old, to_state)
        fulfillment.state = to_state
        await self.db.flush()
        await self.audit(
            action=action,
            actor_id=actor_id,
            resource_type="test_fulfillments",
            resource_id=fulfillment.id,
            input_data={"from": old, "to": to_state, "reason": reason},
            result="SUCCESS",
        )
