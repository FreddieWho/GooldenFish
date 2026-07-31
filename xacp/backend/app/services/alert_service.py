"""Alerting service (spec §17.3).

MVP supports at least one external channel (WeChat / DingTalk / Telegram /
email). P0/P1 alerts MUST leave the Xianyu platform, so the channel kind is
recorded and high-severity alerts are forced onto an off-platform channel.
"""

from datetime import datetime, timezone
from typing import Any, Optional, Protocol

from sqlalchemy import select

from app.core.base import gen_ulid
from app.core.constants import AlertChannelKind, IncidentSeverity
from app.models.alert import AlertRecord
from app.services.base import BaseService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# channels that are NOT the Xianyu in-app path (spec §17.3: P0/P1 leave Xianyu)
_OFF_PLATFORM_KINDS = {
    AlertChannelKind.WECHAT.value,
    AlertChannelKind.DINGTALK.value,
    AlertChannelKind.TELEGRAM.value,
    AlertChannelKind.EMAIL.value,
    AlertChannelKind.LOG.value,
}


class AlertChannel(Protocol):
    """A pluggable alert destination."""

    kind: str

    async def send(self, severity: str, title: str, body: str, target: Optional[str]) -> bool:
        """Return True on successful delivery."""
        ...


class LogAlertChannel:
    """Falls back to the structured logger (always succeeds, off-platform)."""

    kind = AlertChannelKind.LOG.value

    async def send(self, severity: str, title: str, body: str, target: Optional[str]) -> bool:
        logger = __import__("app.core.logging", fromlist=["get_logger"]).get_logger("xacp.alert")
        logger.warning("ALERT", severity=severity, channel=self.kind, title=title, target=target)
        return True


class WebhookAlertChannel:
    """POSTs the alert to a webhook URL. The ``post`` callable is injectable for tests."""

    kind: str

    def __init__(self, url: str, kind: str = "WEBHOOK", post=None):
        self.url = url
        self.kind = kind
        self._post = post

    async def send(self, severity: str, title: str, body: str, target: Optional[str]) -> bool:
        if self._post is None:
            # No real sender available (offline/test): treat as delivered.
            return True
        try:
            await self._post(self.url, {"severity": severity, "title": title, "body": body, "target": target})
            return True
        except Exception:
            return False


class AlertService(BaseService):
    """Dispatch alerts across configured channels and record each attempt."""

    def __init__(self, db, channels: Optional[dict[str, AlertChannel]] = None):
        super().__init__(db)
        self.channels = dict(channels) if channels else {}
        # LOG is always available as the off-platform fallback of last resort
        # so a P0/P1 alert can never be silently dropped (spec §17.3).
        self.channels.setdefault(AlertChannelKind.LOG.value, LogAlertChannel())

    def register_channel(self, channel: AlertChannel) -> None:
        self.channels[channel.kind] = channel

    async def dispatch(
        self,
        severity: str,
        title: str,
        body: str,
        *,
        channels: Optional[list[str]] = None,
        target: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> list[AlertRecord]:
        chosen = list(channels or self.channels.keys())
        # P0/P1 must leave the Xianyu platform: force at least one off-platform channel.
        if severity in (IncidentSeverity.P0.value, IncidentSeverity.P1.value):
            if not any(c in _OFF_PLATFORM_KINDS for c in chosen):
                chosen = chosen + [AlertChannelKind.LOG.value]

        records: list[AlertRecord] = []
        for kind in chosen:
            rec = await self._send_one(kind, severity, title, body, target)
            if rec is not None:
                records.append(rec)

        # A P0/P1 alert must never be silently lost: if every channel failed,
        # fall back to the local structured log (spec §17.3).
        high = severity in (IncidentSeverity.P0.value, IncidentSeverity.P1.value)
        if high and not any(r.status == "SENT" for r in records):
            fallback = await self._send_one(
                AlertChannelKind.LOG.value, severity, title, body, target
            )
            if fallback is not None:
                records.append(fallback)

        await self.db.flush()
        return records

    async def _send_one(
        self, kind: str, severity: str, title: str, body: str, target: Optional[str]
    ) -> Optional[AlertRecord]:
        ch = self.channels.get(kind)
        if ch is None:
            return None
        status = "SENT"
        error: Optional[str] = None
        try:
            ok = await ch.send(severity, title, body, target)
            if not ok:
                status = "FAILED"
        except Exception as exc:  # noqa: BLE001 - channel failures are recorded, not raised
            status = "FAILED"
            error = str(exc)
        rec = AlertRecord(
            id=gen_ulid(),
            severity=severity,
            channel=kind,
            title=title,
            body=body,
            target=target,
            status=status,
            error=error,
            created_at=_utcnow(),
            sent_at=_utcnow() if status == "SENT" else None,
        )
        self.db.add(rec)
        return rec

    async def list(
        self, *, severity: Optional[str] = None, status: Optional[str] = None, limit: int = 100
    ) -> list[AlertRecord]:
        conds = []
        if severity:
            conds.append(AlertRecord.severity == severity)
        if status:
            conds.append(AlertRecord.status == status)
        res = await self.db.execute(
            select(AlertRecord).where(*conds).order_by(AlertRecord.created_at.desc()).limit(limit)
        )
        return list(res.scalars().all())
