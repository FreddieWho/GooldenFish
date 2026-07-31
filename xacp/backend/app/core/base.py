"""Declarative base and shared mixins for all ORM models."""

import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column


class Base(DeclarativeBase):
    """Base class for all ORM models."""

    __abstract__ = True


# Crockford base32 (no I, L, O, U) used by ULID
_ULID_ENCODING = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def gen_ulid() -> str:
    """Generate a 26-char ULID (10-char timestamp + 16-char randomness).

    Pure-Python implementation to avoid native-extension compatibility
    issues on newer Python versions.
    """
    # 48-bit timestamp -> 10 base32 chars
    ts = int(time.time() * 1000)
    ts_chars = []
    for _ in range(10):
        ts_chars.append(_ULID_ENCODING[ts % 32])
        ts //= 32
    ts_part = "".join(reversed(ts_chars))

    # 80-bit randomness (10 bytes) -> 16 base32 chars
    rand = int.from_bytes(os.urandom(10), "big")
    rand_chars = []
    for _ in range(16):
        rand_chars.append(_ULID_ENCODING[rand % 32])
        rand //= 32
    rand_part = "".join(reversed(rand_chars))

    return ts_part + rand_part


class TimestampMixin:
    """Adds created_at / updated_at columns.

    Python-side defaults (not DB server_default/onupdate) so the values live in
    the object's dict after flush — this prevents expired-attribute lazy loads
    when serializing via ``to_dict`` inside an AsyncSession.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ULIDPrimaryKeyMixin:
    """Adds a ULID string primary key column named `id`."""

    @declared_attr
    def id(cls) -> Mapped[str]:
        return mapped_column(String(26), primary_key=True, default=gen_ulid)


def to_dict(self) -> dict[str, Any]:
    """Serialize model columns to a JSON-friendly dict (spec §12 responses)."""
    out: dict[str, Any] = {}
    for col in self.__table__.columns:
        v: Any = getattr(self, col.name)
        if v is None:
            out[col.name] = None
        elif isinstance(v, datetime):
            out[col.name] = v.isoformat()
        elif isinstance(v, Enum):
            out[col.name] = v.value
        elif isinstance(v, Decimal):
            out[col.name] = float(v)
        else:
            out[col.name] = v
    return out


# attach to every mapped model
Base.to_dict = to_dict
