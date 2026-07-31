"""Raw platform event ingestion & persistence service (spec §9.3, §11.5).

Event-first design: persist the raw adapter event *before* any parsing or
processing, so nothing is lost even if downstream parsing fails.

De-duplication priority (spec §9.3):
  1. account_id + adapter_instance_id + platform_event_id   (stable platform ID)
  2. account_id + event_type + payload_hash + time bucket    (fuzzy fallback)

Original events are always retained; parsing/processing failures never delete them.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.base import gen_ulid
from app.core.constants import ActorType, EventStatus
from app.core.dedup import compute_payload_hash, time_bucket
from app.core.result import ValidationError
from app.core.state_machine import EVENT_STATE_MACHINE, InvalidTransitionError
from app.models.event import RawPlatformEvent
from app.services.base import BaseService

# Time-bucket width (seconds) for the fuzzy dedup fallback (spec §9.3).
BUCKET_SECONDS = 60

# Keys we pull out of a raw payload to bind an event to domain entities.
_BINDING_KEYS = ("conversation_id", "item_id", "order_id", "platform_event_id", "event_type")


class EventService(BaseService):
    """Persist and de-duplicate raw platform events; drive the event state machine."""

    # --- Ingestion ---

    async def ingest(
        self,
        adapter_output: Any,
        account_id: str,
        adapter_instance_id: Optional[str] = None,
        actor_id: Optional[str] = None,
    ) -> RawPlatformEvent:
        """Persist a raw event from an adapter.

        ``adapter_output`` may be an :class:`AdapterResult` or a plain dict with the
        same shape (``adapter`` / ``data`` / ``raw_ref`` / ``observed_at`` / ``request_id``
        plus optional binding fields inside ``data``).

        Returns the persisted event, or an already-existing one when the input is a
        duplicate (idempotent).
        """
        adapter, data, raw_ref, observed_at, request_id, ok = self._extract(adapter_output)

        if not ok:
            # Adapter reported a failure: we still persist the raw signal for forensics,
            # but mark it so it is not dispatched for processing.
            data = dict(data or {})
            data.setdefault("_adapter_error", True)

        event_type = data.get("event_type") or data.get("type") or "UNKNOWN"
        payload_hash = compute_payload_hash(data)
        platform_event_id = data.get("platform_event_id")
        bucket = time_bucket(observed_at, BUCKET_SECONDS)

        # 1) De-duplicate before writing (cheap path; unique constraint is the backstop).
        existing = await self._find_existing(
            account_id, adapter_instance_id, platform_event_id, event_type, payload_hash, bucket
        )
        if existing is not None:
            await self.audit(
                action="EVENT_INGEST_DUPLICATE",
                actor_id=actor_id,
                resource_type="raw_platform_events",
                resource_id=existing.id,
                input_data={"account_id": account_id, "platform_event_id": platform_event_id},
                result="SUCCESS",
            )
            return existing

        # 2) Create the raw event (event-first: persist before parse/process).
        event = RawPlatformEvent(
            id=gen_ulid(),
            account_id=account_id,
            adapter_instance_id=adapter_instance_id,
            platform_event_id=platform_event_id,
            event_type=event_type,
            conversation_id=data.get("conversation_id"),
            item_id=data.get("item_id"),
            order_id=data.get("order_id"),
            payload_jsonb=data,
            payload_hash=payload_hash,
            parser_version=None,
            status=EventStatus.RECEIVED.value,
            retry_count=0,
        )
        self.db.add(event)
        try:
            await self.db.flush()
        except IntegrityError:
            # Race: another worker just inserted the same natural key. Treat as dup.
            await self.db.rollback()
            dup = await self._find_existing(
                account_id, adapter_instance_id, platform_event_id, event_type, payload_hash, bucket
            )
            if dup is not None:
                return dup
            raise

        # 3) Durably persisted -> advance state machine RECEIVED -> PERSISTED.
        EVENT_STATE_MACHINE.validate(event.status, EventStatus.PERSISTED.value)
        event.status = EventStatus.PERSISTED.value
        await self.db.flush()
        await self.audit(
            action="EVENT_INGEST",
            actor_type=ActorType.ADAPTER.value if adapter else ActorType.SYSTEM.value,
            actor_id=actor_id or adapter,
            resource_type="raw_platform_events",
            resource_id=event.id,
            input_data={"account_id": account_id, "event_type": event_type,
                        "platform_event_id": platform_event_id, "adapter": adapter,
                        "request_id": request_id, "raw_ref": raw_ref},
            result="SUCCESS",
        )
        return event

    # --- State-machine transitions ---

    async def mark_parsed(
        self,
        event_id: str,
        conversation_id: Optional[str] = None,
        item_id: Optional[str] = None,
        order_id: Optional[str] = None,
        parser_version: Optional[str] = None,
        actor_id: Optional[str] = None,
    ) -> RawPlatformEvent:
        event = await self.get(event_id)
        if event is None:
            from app.core.result import NotFoundError

            raise NotFoundError("event", event_id)
        old = event.status
        EVENT_STATE_MACHINE.validate(old, EventStatus.PARSED.value)
        # Binding may be supplied explicitly or already present on the payload.
        if conversation_id is not None:
            event.conversation_id = conversation_id
        if item_id is not None:
            event.item_id = item_id
        if order_id is not None:
            event.order_id = order_id
        if parser_version is not None:
            event.parser_version = parser_version
        event.status = EventStatus.PARSED.value
        await self.db.flush()
        await self._audit_transition(event, old, "EVENT_PARSE", actor_id,
                                     {"conversation_id": event.conversation_id,
                                      "item_id": event.item_id, "order_id": event.order_id})
        return event

    async def mark_dispatched(self, event_id: str, actor_id: Optional[str] = None) -> RawPlatformEvent:
        return await self._transition(event_id, EventStatus.DISPATCHED.value, "EVENT_DISPATCH", actor_id)

    async def mark_processed(self, event_id: str, actor_id: Optional[str] = None) -> RawPlatformEvent:
        event = await self._transition(event_id, EventStatus.PROCESSED.value, "EVENT_PROCESS", actor_id)
        event.processed_at = datetime.now(timezone.utc)
        await self.db.flush()
        return event

    async def mark_ignored(
        self, event_id: str, reason: Optional[str] = None, actor_id: Optional[str] = None
    ) -> RawPlatformEvent:
        return await self._transition(event_id, EventStatus.IGNORED.value, "EVENT_IGNORE", actor_id,
                                      reason=reason)

    async def mark_failed(
        self, event_id: str, reason: Optional[str] = None, actor_id: Optional[str] = None,
        retry: bool = False,
    ) -> RawPlatformEvent:
        """Mark an event FAILED (increment retry_count).

        If ``retry`` is True, re-enter the pipeline (FAILED -> PERSISTED) for another attempt.
        """
        event = await self.get(event_id)
        if event is None:
            from app.core.result import NotFoundError

            raise NotFoundError("event", event_id)
        old = event.status
        target = EventStatus.PERSISTED.value if retry else EventStatus.FAILED.value
        EVENT_STATE_MACHINE.validate(old, target)
        if not retry:
            event.retry_count = (event.retry_count or 0) + 1
        event.status = target
        await self.db.flush()
        await self._audit_transition(event, old, "EVENT_FAIL" if not retry else "EVENT_RETRY",
                                     actor_id, {"reason": reason, "retry_count": event.retry_count})
        return event

    async def mark_dead_letter(
        self, event_id: str, reason: Optional[str] = None, actor_id: Optional[str] = None
    ) -> RawPlatformEvent:
        return await self._transition(event_id, EventStatus.DEAD_LETTER.value, "EVENT_DEAD_LETTER",
                                      actor_id, reason=reason)

    # --- Reads ---

    async def get(self, event_id: str) -> Optional[RawPlatformEvent]:
        stmt = select(RawPlatformEvent).where(RawPlatformEvent.id == event_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list_for_account(
        self, account_id: str, status: Optional[str] = None, limit: int = 200
    ) -> list[RawPlatformEvent]:
        stmt = select(RawPlatformEvent).where(RawPlatformEvent.account_id == account_id)
        if status:
            stmt = stmt.where(RawPlatformEvent.status == status)
        stmt = stmt.order_by(RawPlatformEvent.received_at.desc()).limit(limit)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    # --- Internals ---

    async def _transition(
        self, event_id: str, to_status: str, action: str, actor_id: Optional[str], reason: Optional[str] = None
    ) -> RawPlatformEvent:
        event = await self.get(event_id)
        if event is None:
            from app.core.result import NotFoundError

            raise NotFoundError("event", event_id)
        old = event.status
        EVENT_STATE_MACHINE.validate(old, to_status)
        event.status = to_status
        await self.db.flush()
        await self._audit_transition(event, old, action, actor_id, {"reason": reason})
        return event

    async def _audit_transition(
        self, event: RawPlatformEvent, old: str, action: str, actor_id: Optional[str], extra: Optional[dict] = None
    ) -> None:
        await self.audit(
            action=action,
            actor_id=actor_id,
            resource_type="raw_platform_events",
            resource_id=event.id,
            input_data={"from": old, "to": event.status, **(extra or {})},
            result="SUCCESS",
        )

    async def _find_existing(
        self,
        account_id: str,
        adapter_instance_id: Optional[str],
        platform_event_id: Optional[str],
        event_type: str,
        payload_hash: str,
        bucket: int,
    ) -> Optional[RawPlatformEvent]:
        if platform_event_id:
            # Priority 1: stable platform event id.
            stmt = select(RawPlatformEvent).where(
                RawPlatformEvent.account_id == account_id,
                RawPlatformEvent.adapter_instance_id == adapter_instance_id,
                RawPlatformEvent.platform_event_id == platform_event_id,
            )
            res = await self.db.execute(stmt)
            return res.scalar_one_or_none()

        # Fallback: fuzzy match within the same (and previous) time bucket. The previous
        # bucket is included so two near-simultaneous ingests that straddle a bucket
        # boundary still collapse to one event (spec §9.3 fuzzy dedup).
        bucket_start = datetime.fromtimestamp(bucket * BUCKET_SECONDS, tz=timezone.utc)
        window_start = bucket_start - timedelta(seconds=BUCKET_SECONDS)
        bucket_end = bucket_start + timedelta(seconds=BUCKET_SECONDS)
        stmt = (
            select(RawPlatformEvent)
            .where(
                RawPlatformEvent.account_id == account_id,
                RawPlatformEvent.event_type == event_type,
                RawPlatformEvent.payload_hash == payload_hash,
                RawPlatformEvent.platform_event_id.is_(None),
                RawPlatformEvent.received_at >= window_start,
                RawPlatformEvent.received_at < bucket_end,
            )
            .order_by(RawPlatformEvent.received_at.asc())
            .limit(1)
        )
        res = await self.db.execute(stmt)
        return res.scalars().first()

    @staticmethod
    def _extract(adapter_output: Any):
        """Normalize an AdapterResult or dict into (adapter, data, raw_ref, observed_at, request_id, ok)."""
        if adapter_output is None:
            raise ValidationError("adapter_output is required for event ingestion")
        # AdapterResult envelope (has a to_dict method).
        if hasattr(adapter_output, "to_dict") or hasattr(adapter_output, "data"):
            adapter = getattr(adapter_output, "adapter", None)
            data = getattr(adapter_output, "data", None) or {}
            raw_ref = getattr(adapter_output, "raw_ref", None)
            observed_at = getattr(adapter_output, "observed_at", None)
            request_id = getattr(adapter_output, "request_id", None)
            ok = getattr(adapter_output, "ok", True)
            return adapter, dict(data), raw_ref, observed_at, request_id, ok
        if isinstance(adapter_output, dict):
            adapter = adapter_output.get("adapter")
            data = adapter_output.get("data") or adapter_output.get("payload") or {}
            raw_ref = adapter_output.get("raw_ref")
            observed_at = adapter_output.get("observed_at")
            request_id = adapter_output.get("request_id")
            ok = adapter_output.get("ok", True)
            return adapter, dict(data), raw_ref, observed_at, request_id, ok
        raise ValidationError("adapter_output must be an AdapterResult or dict")
