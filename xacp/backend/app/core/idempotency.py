"""Idempotency key generation and helpers (spec §3.3, §9.3, §9.8, §15)."""

import hashlib
import json
import uuid
from typing import Iterable


def generate_idempotency_key(prefix: str = "") -> str:
    """Generate a random UUID-based idempotency key."""
    k = uuid.uuid4().hex
    return f"{prefix}_{k}" if prefix else k


def make_deterministic_key(*parts: str) -> str:
    """Deterministic idempotency key from business identity parts.

    Used where the same business operation must always map to the same key,
    e.g. fulfillment key = account_id + order_id + version (spec §9.8).
    """
    joined = "|".join(parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def fulfillment_key(account_id: str, order_id: str, version: int = 1) -> str:
    """Idempotency key for test fulfillment (spec §9.8)."""
    return make_deterministic_key(account_id, order_id, str(version))


def item_op_key(account_id: str, item_id: str, op: str, nonce: str | None = None) -> str:
    """Idempotency key for item write operations (spec §9.4, §12.2)."""
    parts = [account_id, item_id, op]
    if nonce:
        parts.append(nonce)
    return make_deterministic_key(*parts)


def order_op_key(account_id: str, order_id: str, op: str, nonce: str | None = None) -> str:
    """Idempotency key for order write operations (spec §9.x)."""
    parts = [account_id, order_id, op]
    if nonce:
        parts.append(nonce)
    return make_deterministic_key(*parts)


def normalize_iterable(items: Iterable) -> tuple:
    """Normalize an iterable for hashing."""
    return tuple(items)
