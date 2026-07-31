"""Outbox & task-execution service (spec §15).

Every external write (send message, publish item, deliver) is first persisted to
`outbox_actions` in PENDING state and later executed by a worker. This guarantees
at-least-once delivery with exactly-once business effect via the idempotency key.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.base import gen_ulid
from app.core.constants import ActorType, OutboxState
from app.core.idempotency import generate_idempotency_key
from app.core.retry import classify, is_retryable
from app.core.state_machine import OUTBOX_STATE_MACHINE, InvalidTransitionError
from app.models.outbox import OutboxAction
from app.services.base import BaseService

# base backoff for retryable failures (exponential-ish, capped)
_BASE_BACKOFF = timedelta(seconds=30)
_MAX_BACKOFF = timedelta(hours=1)


def _utcdnow() -> datetime:
    return datetime.now(timezone.utc)


class OutboxService(BaseService):
    """Reliable queue for external-write actions."""

    async def enqueue(
        self,
        action_type: str,
        payload: dict[str, Any],
        account_id: str,
        *,
        resource_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        run_at: Optional[datetime] = None,
    ) -> OutboxAction:
        """Persist a new external-write action (idempotent by idempotency_key)."""
        if idempotency_key is None:
            idempotency_key = generate_idempotency_key(action_type)
        existing = await self.get_by_idempotency(idempotency_key)
        if existing is not None:
            return existing
        action = OutboxAction(
            id=gen_ulid(),
            account_id=account_id,
            action_type=action_type,
            resource_id=resource_id,
            idempotency_key=idempotency_key,
            payload_jsonb=payload,
            state=OutboxState.PENDING.value,
            next_attempt_at=run_at,
        )
        self.db.add(action)
        try:
            await self.db.flush()
        except IntegrityError:
            await self.db.rollback()
            found = await self.get_by_idempotency(idempotency_key)
            if found is not None:
                return found
            raise
        return action

    async def get(self, action_id: str) -> Optional[OutboxAction]:
        stmt = select(OutboxAction).where(OutboxAction.id == action_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def get_by_idempotency(self, idempotency_key: str) -> Optional[OutboxAction]:
        stmt = select(OutboxAction).where(
            OutboxAction.idempotency_key == idempotency_key
        )
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def claim(self, *, limit: int = 10, now: Optional[datetime] = None) -> list[OutboxAction]:
        """Atomically claim due actions (PENDING, or FAILED_RETRYABLE past backoff)."""
        now = now or _utcdnow()
        stmt = (
            select(OutboxAction)
            .where(
                OutboxAction.state.in_(
                    [OutboxState.PENDING.value, OutboxState.FAILED_RETRYABLE.value]
                ),
                OutboxAction.next_attempt_at.is_(None)
                | (OutboxAction.next_attempt_at <= now),
            )
            .order_by(OutboxAction.next_attempt_at.asc().nullslast(), OutboxAction.created_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        res = await self.db.execute(stmt)
        actions = list(res.scalars().all())
        for a in actions:
            self._transition(a, OutboxState.CLAIMED.value)
        await self.db.flush()
        return actions

    async def mark_executing(self, action_id: str) -> OutboxAction:
        a = await self.get(action_id)
        if a is None:
            raise NotFoundError(f"outbox action {action_id} not found")
        self._transition(a, OutboxState.EXECUTING.value)
        await self.db.flush()
        return a

    async def succeed(self, action_id: str) -> OutboxAction:
        a = await self.get(action_id)
        if a is None:
            raise NotFoundError(f"outbox action {action_id} not found")
        self._transition(a, OutboxState.SUCCEEDED.value)
        a.completed_at = _utcdnow()
        await self.db.flush()
        return a

    async def fail(
        self,
        action_id: str,
        *,
        error_type: Optional[str] = None,
        error: Optional[str] = None,
        verify: bool = False,
    ) -> OutboxAction:
        """Record a failure, classifying it into retryable / final / verify."""
        a = await self.get(action_id)
        if a is None:
            raise NotFoundError(f"outbox action {action_id} not found")
        a.attempt_count += 1
        a.last_error = (error or "")[:1000]

        kind = "VERIFY" if verify else classify(error_type)
        if kind == "RETRYABLE" or (kind == "VERIFY" and is_retryable(error_type)):
            self._transition(a, OutboxState.FAILED_RETRYABLE.value)
            backoff = min(_BASE_BACKOFF * (2 ** (a.attempt_count - 1)), _MAX_BACKOFF)
            a.next_attempt_at = _utcdnow() + backoff
        elif kind == "VERIFY":
            # unknown result: keep retryable but flagged for platform verification
            self._transition(a, OutboxState.FAILED_RETRYABLE.value)
            a.next_attempt_at = _utcdnow() + _BASE_BACKOFF
        else:
            self._transition(a, OutboxState.FAILED_FINAL.value)
        await self.db.flush()
        return a

    async def block_by_circuit(self, action_id: str) -> OutboxAction:
        a = await self.get(action_id)
        if a is None:
            raise NotFoundError(f"outbox action {action_id} not found")
        self._transition(a, OutboxState.BLOCKED_BY_CIRCUIT.value)
        await self.db.flush()
        return a

    async def unblock(self, action_id: str) -> OutboxAction:
        """Re-enter the flow when the blocking circuit closes."""
        a = await self.get(action_id)
        if a is None:
            raise NotFoundError(f"outbox action {action_id} not found")
        self._transition(a, OutboxState.PENDING.value)
        a.next_attempt_at = None
        await self.db.flush()
        return a

    async def list_pending(
        self,
        *,
        account_id: Optional[str] = None,
        action_type: Optional[str] = None,
        limit: int = 100,
    ) -> list[OutboxAction]:
        conds = [
            OutboxAction.state.in_(
                [OutboxState.PENDING.value, OutboxState.FAILED_RETRYABLE.value]
            )
        ]
        if account_id:
            conds.append(OutboxAction.account_id == account_id)
        if action_type:
            conds.append(OutboxAction.action_type == action_type)
        stmt = select(OutboxAction).where(*conds).order_by(OutboxAction.created_at.asc()).limit(limit)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    # --- internal ---
    def _transition(self, action: OutboxAction, new_state: str) -> None:
        OUTBOX_STATE_MACHINE.validate(action.state, new_state)
        action.state = new_state


class OutboxWorker:
    """Scheduling skeleton for executing claimed outbox actions.

    The actual platform call is injected via `handlers[action_type]` returning an
    awaitable that accepts (payload, action) and may raise an error carrying an
    `error_type` attribute (AdapterErrorType) for retry classification.
    """

    def __init__(
        self,
        outbox: OutboxService,
        handlers: Optional[dict[str, Callable]] = None,
    ):
        self.outbox = outbox
        self.handlers = handlers or {}

    async def step(self, *, batch: int = 10) -> int:
        """Execute one batch of due actions. Returns the number processed."""
        actions = await self.outbox.claim(limit=batch)
        processed = 0
        for a in actions:
            processed += 1
            try:
                await self.outbox.mark_executing(a.id)
                handler = self.handlers.get(a.action_type)
                if handler is None:
                    raise RuntimeError(f"no handler for {a.action_type}")
                await handler(a.payload_jsonb, a)
                await self.outbox.succeed(a.id)
            except Exception as exc:  # noqa: BLE001 - classify and requeue
                err_type = getattr(exc, "error_type", None)
                await self.outbox.fail(a.id, error_type=err_type, error=str(exc)[:900])
        return processed


# local import to avoid circular import at module load
from app.core.result import NotFoundError  # noqa: E402
