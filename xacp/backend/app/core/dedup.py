"""Event de-duplication helpers (spec §9.3)."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any


def compute_payload_hash(payload: Any) -> str:
    """Stable SHA-256 hash of a JSON-serializable payload (sorted keys)."""
    raw = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def time_bucket(dt: datetime | None = None, bucket_seconds: int = 60) -> int:
    """Time bucket (epoch seconds / bucket_seconds) for fuzzy dedup fallback."""
    ts = dt or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return int(ts.timestamp()) // bucket_seconds


def dedup_identity(
    account_id: str,
    adapter_instance_id: str | None,
    platform_event_id: str | None,
    payload_hash: str,
    bucket: int | None = None,
) -> tuple:
    """Compute the de-duplication identity for a raw event.

    Priority (spec §9.3):
      1. adapter + account_id + platform_event_id  (stable platform ID)
      2. account_id + event_type/payload_hash + time bucket (fallback)
    """
    if platform_event_id:
        return (account_id, adapter_instance_id, platform_event_id)
    return (account_id, payload_hash, bucket if bucket is not None else time_bucket())
