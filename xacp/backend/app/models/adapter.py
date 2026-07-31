"""Adapter instance model."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin


class AdapterInstance(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A registered Adapter process/instance."""

    __tablename__ = "adapter_instances"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    capabilities_json: Mapped[dict] = mapped_column(jsonb(), default=dict, nullable=False)
    health_status: Mapped[str] = mapped_column(String(30), default="UNKNOWN", nullable=False, index=True)
    last_health_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
