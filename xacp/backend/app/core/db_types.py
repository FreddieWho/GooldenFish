"""Cross-database JSON column helper.

Uses PostgreSQL JSONB in production (spec §7.4) and falls back to generic
JSON on SQLite, so the schema can be validated locally without Postgres.
"""

from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import Variant


def jsonb() -> Variant:
    """JSONB on Postgres, JSON on SQLite (and other non-postgres dialects).

    Primary type is JSON so autogenerate renders cleanly; on PostgreSQL the
    variant resolves to JSONB (spec §7.4 requirement).
    """
    return JSON().with_variant(JSONB(), "postgresql")
