"""Order state service (spec §9.x, §11.x).

Manages the local mirror of Xianyu orders: event-first sync from platform order
state, the ORDER_STATE_MACHINE lifecycle (paid / fulfillment / completion), the
refund flow, and cancel. Platform-mutating operations (confirm delivery, refund,
cancel) are guarded by write_enabled + circuit + deterministic idempotency keys
(OrderOperation), matching the exactly-once pattern used by ItemService.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import ActorType, CircuitScope, OrderState
from app.core.idempotency import order_op_key
from app.core.result import CircuitOpenError, ForbiddenError, NotFoundError
from app.core.state_machine import ORDER_STATE_MACHINE, InvalidTransitionError
from app.models.account import XianyuAccount
from app.models.order import Order, OrderOperation, OrderStateHistory
from app.schemas.order import OrderCreate
from app.services.base import BaseService
from app.services.circuit_service import CircuitService


# Canonical forward lifecycle path used by promote-style transitions.
_ORDER_HAPPY_PATH = [
    OrderState.DISCOVERED.value,
    OrderState.PENDING_PAYMENT.value,
    OrderState.PAID.value,
    OrderState.PENDING_FULFILLMENT.value,
    OrderState.FULFILLING.value,
    OrderState.FULFILLED.value,
    OrderState.COMPLETED.value,
]

# Best-effort mapping of platform order status strings to local OrderState during sync.
_PLATFORM_ORDER_STATE_MAP: Dict[str, str] = {
    "WAIT_BUYER_PAY": OrderState.PENDING_PAYMENT.value,
    "PENDING_PAYMENT": OrderState.PENDING_PAYMENT.value,
    "PAID": OrderState.PAID.value,
    "WAIT_SELLER_SEND": OrderState.PENDING_FULFILLMENT.value,
    "PENDING_FULFILLMENT": OrderState.PENDING_FULFILLMENT.value,
    "SHIPPED": OrderState.FULFILLING.value,
    "FULFILLING": OrderState.FULFILLING.value,
    "DELIVERED": OrderState.FULFILLED.value,
    "FULFILLED": OrderState.FULFILLED.value,
    "SUCCESS": OrderState.COMPLETED.value,
    "COMPLETED": OrderState.COMPLETED.value,
    "REFUND": OrderState.REFUND_REQUESTED.value,
    "REFUND_REQUESTED": OrderState.REFUND_REQUESTED.value,
    "REFUNDED": OrderState.REFUNDED.value,
    "CLOSED": OrderState.CANCELLED.value,
    "CANCELLED": OrderState.CANCELLED.value,
}

# Platform-mutating capabilities (circuit scopes).
_CAP_CONFIRM_DELIVERY = "ORDER_CONFIRM_DELIVERY"
_CAP_REFUND = "ORDER_REFUND"
_CAP_CANCEL = "ORDER_CANCEL"


class OrderService(BaseService):
    """Manage Xianyu orders: sync, lifecycle, refund, cancel."""

    def __init__(self, db, circuit: Optional[CircuitService] = None):
        super().__init__(db)
        self.circuit = circuit or CircuitService(db)

    # --- CRUD ---

    async def create(self, account_id: str, data: OrderCreate, actor_id: Optional[str] = None) -> Order:
        # dedup by platform_order_id per account (event-first: same platform order = same local order)
        if data.platform_order_id:
            existing = await self.get_by_platform_order_id(account_id, data.platform_order_id)
            if existing is not None:
                return existing
        await self._get_account(account_id)  # 404 if missing
        order = Order(
            id=gen_ulid(),
            account_id=account_id,
            platform_order_id=data.platform_order_id,
            platform_item_id=data.platform_item_id,
            buyer_platform_id=data.buyer_platform_id,
            state=OrderState.DISCOVERED.value,
            amount=data.amount,
            currency=data.currency or "CNY",
            platform_state=data.platform_state,
            raw_snapshot_jsonb=data.raw_snapshot,
        )
        self.db.add(order)
        await self.db.flush()
        await self.audit(
            action="ORDER_CREATE",
            actor_id=actor_id,
            resource_type="orders",
            resource_id=order.id,
            input_data=data.model_dump(),
            result="SUCCESS",
        )
        return order

    async def get(self, order_id: str) -> Optional[Order]:
        stmt = select(Order).where(Order.id == order_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def get_by_platform_order_id(self, account_id: str, platform_order_id: str) -> Optional[Order]:
        stmt = select(Order).where(
            Order.account_id == account_id, Order.platform_order_id == platform_order_id
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_account(self, account_id: str, state: Optional[str] = None) -> list[Order]:
        stmt = select(Order).where(Order.account_id == account_id)
        if state:
            stmt = stmt.where(Order.state == state)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    # --- Event-first sync from platform ---

    async def sync_platform_state(
        self,
        account_id: str,
        platform_order_id: str,
        platform_state: Optional[str] = None,
        *,
        amount: Optional[float] = None,
        snapshot: Optional[dict] = None,
        source_event_id: Optional[str] = None,
        actor_id: Optional[str] = None,
    ) -> Order:
        order = await self.get_by_platform_order_id(account_id, platform_order_id)
        if order is None:
            order = await self.create(
                account_id,
                OrderCreate(
                    platform_order_id=platform_order_id,
                    amount=amount,
                    platform_state=platform_state,
                    raw_snapshot=snapshot,
                ),
                actor_id=actor_id,
            )
        # idempotency: skip if this exact source event already processed for this order
        if source_event_id and await self._history_has_source(order.id, source_event_id):
            return order
        order.platform_state = platform_state
        if amount is not None:
            order.amount = amount
        if snapshot is not None:
            order.raw_snapshot_jsonb = snapshot
        order.last_synced_at = datetime.now(timezone.utc)
        if platform_state:
            mapped = _PLATFORM_ORDER_STATE_MAP.get(platform_state)
            if mapped and mapped != order.state:
                try:
                    if mapped in _ORDER_HAPPY_PATH:
                        await self._promote(order, mapped, actor_id, "ORDER_SYNC")
                    else:
                        await self._advance(order, mapped, "ORDER_SYNC", actor_id,
                                            reason=f"platform:{platform_state}")
                    if mapped == OrderState.PAID.value:
                        order.paid_at = order.paid_at or datetime.now(timezone.utc)
                    elif mapped == OrderState.FULFILLED.value:
                        order.fulfilled_at = order.fulfilled_at or datetime.now(timezone.utc)
                except InvalidTransitionError:
                    # spec §9.7: platform/local conflict — keep local state but record conflict audit
                    await self.audit(
                        action="ORDER_SYNC_CONFLICT",
                        actor_id=actor_id,
                        resource_type="orders",
                        resource_id=order.id,
                        input_data={
                            "local_state": order.state,
                            "platform_state": platform_state,
                            "mapped": mapped,
                            "source_event_id": source_event_id,
                        },
                        result="CONFLICT",
                    )
        await self.audit(
            action="ORDER_SYNC",
            actor_id=actor_id,
            resource_type="orders",
            resource_id=order.id,
            input_data={"platform_state": platform_state, "source_event_id": source_event_id},
            result="SUCCESS",
        )
        return order

    # --- Local lifecycle advances (forward promotion along the happy path) ---

    async def mark_paid(self, order_id: str, actor_id: Optional[str] = None) -> Order:
        order = await self._require(order_id)
        await self._promote(order, OrderState.PAID.value, actor_id, "ORDER")
        order.paid_at = order.paid_at or datetime.now(timezone.utc)
        await self.db.flush()
        return order

    async def begin_fulfillment(self, order_id: str, actor_id: Optional[str] = None) -> Order:
        order = await self._require(order_id)
        await self._promote(order, OrderState.FULFILLING.value, actor_id, "ORDER")
        return order

    async def mark_fulfilled(self, order_id: str, actor_id: Optional[str] = None) -> Order:
        order = await self._require(order_id)
        await self._promote(order, OrderState.FULFILLED.value, actor_id, "ORDER")
        order.fulfilled_at = order.fulfilled_at or datetime.now(timezone.utc)
        await self.db.flush()
        return order

    # --- Platform-mutating operations (write_enabled + circuit + idempotency) ---

    async def confirm_delivery(
        self, order_id: str, actor_id: Optional[str] = None, *, force: bool = False
    ) -> Order:
        order = await self._require(order_id)
        account = await self._get_account(order.account_id)
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if not force and await self.circuit.is_open(
            CircuitScope.ACCOUNT.value, account.id, _CAP_CONFIRM_DELIVERY
        ):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, _CAP_CONFIRM_DELIVERY)
        # idempotent: already completed => no-op
        if order.state == OrderState.COMPLETED.value:
            return order
        idem = order_op_key(account.id, order.id, "CONFIRM_DELIVERY")
        existing = await self._find_op(order.id, idem)
        if existing is not None and existing.status == "SUCCEEDED":
            return order
        op = await self._record_op(order, "CONFIRM_DELIVERY", idem, {}, initiated_by=actor_id)
        await self._promote(order, OrderState.COMPLETED.value, actor_id, "ORDER")
        await self._complete_op(op, response={"state": order.state}, success=True)
        return order

    async def request_refund(
        self,
        order_id: str,
        actor_id: Optional[str] = None,
        *,
        reason: Optional[str] = None,
        force: bool = False,
    ) -> Order:
        order = await self._require(order_id)
        account = await self._get_account(order.account_id)
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if not force and await self.circuit.is_open(
            CircuitScope.ACCOUNT.value, account.id, _CAP_REFUND
        ):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, _CAP_REFUND)
        # idempotent: already in a refund state => no-op
        if order.state in (
            OrderState.REFUND_REQUESTED.value,
            OrderState.REFUNDING.value,
            OrderState.REFUNDED.value,
        ):
            return order
        idem = order_op_key(account.id, order.id, "REFUND_REQUEST", reason or "")
        existing = await self._find_op(order.id, idem)
        if existing is not None and existing.status == "SUCCEEDED":
            return order
        op = await self._record_op(order, "REFUND_REQUEST", idem, {"reason": reason}, initiated_by=actor_id)
        await self._advance(order, OrderState.REFUND_REQUESTED.value, "ORDER_REFUND_REQUEST", actor_id, reason=reason)
        order.refund_state = OrderState.REFUND_REQUESTED.value
        await self._complete_op(op, response={"state": order.state}, success=True)
        return order

    async def confirm_refund(self, order_id: str, actor_id: Optional[str] = None, *, force: bool = False) -> Order:
        order = await self._require(order_id)
        account = await self._get_account(order.account_id)
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if not force and await self.circuit.is_open(
            CircuitScope.ACCOUNT.value, account.id, _CAP_REFUND
        ):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, _CAP_REFUND)
        if order.state == OrderState.REFUNDED.value:
            return order
        idem = order_op_key(account.id, order.id, "CONFIRM_REFUND")
        existing = await self._find_op(order.id, idem)
        if existing is not None and existing.status == "SUCCEEDED":
            return order
        op = await self._record_op(order, "CONFIRM_REFUND", idem, {}, initiated_by=actor_id)
        # REFUND_REQUESTED -> REFUNDING -> REFUNDED (or straight to REFUNDED if machine allows)
        if order.state == OrderState.REFUND_REQUESTED.value:
            await self._advance(order, OrderState.REFUNDING.value, "ORDER_REFUNDING", actor_id)
        await self._advance(order, OrderState.REFUNDED.value, "ORDER_REFUNDED", actor_id)
        order.refund_state = OrderState.REFUNDED.value
        await self._complete_op(op, response={"state": order.state}, success=True)
        return order

    async def cancel(self, order_id: str, actor_id: Optional[str] = None, *, force: bool = False) -> Order:
        order = await self._require(order_id)
        account = await self._get_account(order.account_id)
        if not account.write_enabled:
            raise ForbiddenError("account writes are disabled")
        if not force and await self.circuit.is_open(
            CircuitScope.ACCOUNT.value, account.id, _CAP_CANCEL
        ):
            raise CircuitOpenError(CircuitScope.ACCOUNT.value, _CAP_CANCEL)
        # cancel must go through the state machine; invalid from terminal states raises InvalidTransitionError
        await self._advance(order, OrderState.CANCELLED.value, "ORDER_CANCEL", actor_id)
        return order

    # --- Internals ---

    async def _require(self, order_id: str) -> Order:
        order = await self.get(order_id)
        if order is None:
            raise NotFoundError("order", order_id)
        return order

    async def _get_account(self, account_id: str) -> XianyuAccount:
        stmt = select(XianyuAccount).where(XianyuAccount.id == account_id)
        res = await self.db.execute(stmt)
        acct = res.scalar_one_or_none()
        if acct is None:
            raise NotFoundError("account", account_id)
        return acct

    async def _advance(
        self, order, to_state: str, action: str, actor_id: Optional[str],
        *, reason: Optional[str] = None, source_event_id: Optional[str] = None,
    ) -> None:
        old = order.state
        ORDER_STATE_MACHINE.validate(old, to_state)
        order.state = to_state
        hist = OrderStateHistory(
            id=gen_ulid(),
            order_id=order.id,
            from_state=old,
            to_state=to_state,
            reason=reason,
            source_event_id=source_event_id,
            actor_type=self._actor_type(actor_id),
        )
        self.db.add(hist)
        await self.db.flush()
        await self.audit(
            action=action,
            actor_id=actor_id,
            resource_type="orders",
            resource_id=order.id,
            input_data={"from": old, "to": to_state, "reason": reason},
            result="SUCCESS",
        )

    async def _promote(self, order, target: str, actor_id: Optional[str], base_action: str) -> None:
        """Walk the canonical happy path forward from the current state to target."""
        if target not in _ORDER_HAPPY_PATH:
            raise InvalidTransitionError(order.state, target)
        cur = _ORDER_HAPPY_PATH.index(order.state)
        tgt = _ORDER_HAPPY_PATH.index(target)
        if cur > tgt:
            raise InvalidTransitionError(order.state, target)
        i = cur
        while i < tgt:
            nxt = _ORDER_HAPPY_PATH[i + 1]
            await self._advance(order, nxt, f"{base_action}_{nxt}", actor_id)
            i += 1

    def _actor_type(self, actor_id: Optional[str]) -> str:
        if actor_id is None:
            return ActorType.SYSTEM.value
        return ActorType.USER.value

    async def _history_has_source(self, order_id: str, source_event_id: str) -> bool:
        stmt = select(OrderStateHistory.id).where(
            OrderStateHistory.order_id == order_id,
            OrderStateHistory.source_event_id == source_event_id,
        )
        res = await self.db.execute(stmt)
        return res.first() is not None

    async def _record_op(
        self, order, op_type: str, idem_key: str, request: dict,
        initiated_by: Optional[str] = None, status: str = "PENDING", response: Optional[dict] = None,
    ) -> OrderOperation:
        op = OrderOperation(
            id=gen_ulid(),
            order_id=order.id,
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

    async def _complete_op(self, op: OrderOperation, response: Optional[dict] = None, success: bool = True) -> None:
        op.status = "SUCCEEDED" if success else "FAILED"
        op.response_jsonb = response
        op.completed_at = datetime.now(timezone.utc)
        await self.db.flush()

    async def _find_op(self, order_id: str, idem_key: str) -> Optional[OrderOperation]:
        stmt = select(OrderOperation).where(
            OrderOperation.order_id == order_id, OrderOperation.idempotency_key == idem_key
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()
