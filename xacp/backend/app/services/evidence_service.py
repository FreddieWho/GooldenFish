"""Evidence bundle service (spec §9.18, §11.27).

Every agent run must produce a complete manifest that passes a sensitive-data
scan before the deterministic validator can grant SUCCEEDED.
"""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import CompletenessStatus, ScanStatus
from app.core.result import NotFoundError
from app.core.sandbox import scan_sensitive
from app.models.evidence import EvidenceBundle
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# spec §9.18 required evidence bundle entries
REQUIRED_MANIFEST_ENTRIES = [
    "manifest.json",
    "task.json",
    "plan.json",
    "environment.json",
    "repositories.json",
    "commands.jsonl",
    "tool_invocations.jsonl",
    "file_changes.patch",
    "tests/",
    "logs/",
    "security_findings.json",
    "final_report.md",
    "attestation.json",
]

# optional but recorded
OPTIONAL_MANIFEST_ENTRIES = ["screenshots/", "artifacts/", "open_questions.md"]


class EvidenceService(BaseService):
    """Build, hash, scan and verify agent-run evidence bundles."""

    async def create(
        self,
        storage_ref: str,
        manifest: dict[str, Any],
        *,
        attestation: Optional[dict[str, Any]] = None,
    ) -> EvidenceBundle:
        """Create a bundle record from a manifest {entry_name: metadata}."""
        bundle = EvidenceBundle(
            id=gen_ulid(),
            storage_ref=storage_ref,
            manifest_hash=self.hash_manifest(manifest),
            completeness_status=(
                CompletenessStatus.COMPLETE.value
                if not self.missing_entries(manifest)
                else CompletenessStatus.INCOMPLETE.value
            ),
            sensitive_data_scan_status=ScanStatus.NOT_SCANNED.value,
            attestation_jsonb={
                **(attestation or {}),
                "manifest_entries": sorted(manifest.keys()),
                "missing_entries": self.missing_entries(manifest),
            },
            created_at=_utcnow(),
        )
        self.db.add(bundle)
        await self.db.flush()
        return bundle

    async def get(self, bundle_id: str) -> Optional[EvidenceBundle]:
        res = await self.db.execute(select(EvidenceBundle).where(EvidenceBundle.id == bundle_id))
        return res.scalar_one_or_none()

    async def scan(self, bundle_id: str, contents: dict[str, str]) -> EvidenceBundle:
        """Run the sensitive-data scan over textual bundle contents."""
        bundle = await self._require(bundle_id)
        findings: list[dict[str, Any]] = []
        for name, text in contents.items():
            for f in scan_sensitive(text):
                findings.append({**f, "file": name})
        bundle.sensitive_data_scan_status = (
            ScanStatus.FINDINGS.value if findings else ScanStatus.CLEAN.value
        )
        bundle.attestation_jsonb = {
            **(bundle.attestation_jsonb or {}),
            "sensitive_findings": findings,
            "scanned_at": _utcnow().isoformat(),
        }
        await self.db.flush()
        return bundle

    async def is_publishable(self, bundle_id: str) -> bool:
        """A bundle may back a SUCCEEDED run only when complete and clean."""
        bundle = await self.get(bundle_id)
        if bundle is None:
            return False
        return (
            bundle.completeness_status == CompletenessStatus.COMPLETE.value
            and bundle.sensitive_data_scan_status == ScanStatus.CLEAN.value
        )

    # --- helpers ---
    @staticmethod
    def missing_entries(manifest: dict[str, Any]) -> list[str]:
        present = set(manifest.keys())
        return [e for e in REQUIRED_MANIFEST_ENTRIES if e not in present]

    @staticmethod
    def hash_manifest(manifest: dict[str, Any]) -> str:
        payload = json.dumps(manifest, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    async def _require(self, bundle_id: str) -> EvidenceBundle:
        bundle = await self.get(bundle_id)
        if bundle is None:
            raise NotFoundError("evidence bundle", bundle_id)
        return bundle
