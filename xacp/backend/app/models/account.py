"""Xianyu account and credential models."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db_types import jsonb

from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin
from app.core.constants import AccountStatus


class XianyuAccount(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """A managed Xianyu account."""

    __tablename__ = "xianyu_accounts"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    platform_user_id: Mapped[str | None] = mapped_column(String(100), index=True, nullable=True)
    adapter_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    adapter_account_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)

    status: Mapped[str] = mapped_column(
        String(30), default=AccountStatus.DISABLED.value, nullable=False, index=True
    )
    automation_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    write_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    browser_profile_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_health_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # JSONB for flexible risk/error metadata
    last_error_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    risk_metadata_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)


class AccountCredential(Base, ULIDPrimaryKeyMixin, TimestampMixin):
    """Encrypted credential (Cookie / Token / API Key) for an account."""

    __tablename__ = "account_credentials"

    account_id: Mapped[str] = mapped_column(
        ForeignKey("xianyu_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    credential_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    encrypted_value: Mapped[str] = mapped_column(String(4096), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int] = mapped_column(default=1, nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
