"""Evidence bundle model (spec §11.27, §9.18).

Every agent run must produce a complete, sensitive-data-scanned evidence bundle
before it can be validated as SUCCEEDED.
"""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, ULIDPrimaryKeyMixin
from app.core.constants import CompletenessStatus, ScanStatus
from app.core.db_types import jsonb


class EvidenceBundle(Base, ULIDPrimaryKeyMixin):
    """Immutable evidence manifest for an agent run."""

    __tablename__ = "evidence_bundles"

    storage_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    manifest_hash: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    completeness_status: Mapped[str] = mapped_column(
        String(16), default=CompletenessStatus.INCOMPLETE.value, nullable=False, index=True
    )
    sensitive_data_scan_status: Mapped[str] = mapped_column(
        String(16), default=ScanStatus.NOT_SCANNED.value, nullable=False, index=True
    )
    attestation_jsonb: Mapped[dict | None] = mapped_column(jsonb(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
