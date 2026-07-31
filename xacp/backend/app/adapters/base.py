"""Adapter Gateway: Protocol, result envelope, errors, and base class.

Implements spec §9.2 (Adapter Contract, standard output, error classification).
"""

from datetime import datetime, timezone
from typing import Any, AsyncIterator, Protocol, runtime_checkable

from app.core.constants import AdapterErrorType


@runtime_checkable
class XianyuAdapter(Protocol):
    """Contract that every Xianyu adapter must satisfy (spec §9.2)."""

    adapter_type: str

    async def health_check(self, account_ref: str) -> dict: ...
    async def get_auth_status(self, account_ref: str) -> dict: ...
    async def refresh_session(self, account_ref: str) -> dict: ...

    async def watch_events(
        self, account_ref: str, cursor: str | None = None
    ) -> AsyncIterator[dict]: ...

    async def list_conversations(self, account_ref: str) -> list[dict]: ...
    async def get_message_history(
        self, account_ref: str, conversation_id: str, cursor: str | None = None
    ) -> dict: ...
    async def send_message(
        self,
        account_ref: str,
        conversation_id: str,
        recipient_id: str,
        content: dict,
        idempotency_key: str,
    ) -> dict: ...

    async def get_item(self, account_ref: str, item_id: str) -> dict: ...
    async def list_items(self, account_ref: str) -> list[dict]: ...
    async def publish_item(
        self, account_ref: str, payload: dict, idempotency_key: str
    ) -> dict: ...
    async def update_item(
        self, account_ref: str, item_id: str, payload: dict, idempotency_key: str
    ) -> dict: ...
    async def unpublish_item(
        self, account_ref: str, item_id: str, idempotency_key: str
    ) -> dict: ...

    async def get_order(self, account_ref: str, order_id: str) -> dict: ...
    async def list_orders(self, account_ref: str, cursor: str | None = None) -> dict: ...
    async def confirm_delivery(
        self, account_ref: str, order_id: str, payload: dict, idempotency_key: str
    ) -> dict: ...


class AdapterResult:
    """Standard adapter output envelope (spec §9.2)."""

    def __init__(
        self,
        ok: bool,
        adapter: str,
        account_ref: str,
        request_id: str | None = None,
        data: dict | None = None,
        raw_ref: str | None = None,
        observed_at: datetime | None = None,
        error_type: str | None = None,
        retryable: bool | None = None,
        risk_level: str | None = None,
        message: str | None = None,
    ):
        self.ok = ok
        self.adapter = adapter
        self.account_ref = account_ref
        self.request_id = request_id
        self.data = data or {}
        self.raw_ref = raw_ref
        self.observed_at = observed_at or datetime.now(timezone.utc)
        self.error_type = error_type
        self.retryable = retryable
        self.risk_level = risk_level
        self.message = message

    def to_dict(self) -> dict:
        if self.ok:
            return {
                "ok": True,
                "adapter": self.adapter,
                "account_ref": self.account_ref,
                "request_id": self.request_id,
                "data": self.data,
                "raw_ref": self.raw_ref,
                "observed_at": self.observed_at.isoformat(),
            }
        return {
            "ok": False,
            "error_type": self.error_type,
            "retryable": bool(self.retryable),
            "risk_level": self.risk_level or "LOW",
            "message": self.message,
            "raw_ref": self.raw_ref,
            "adapter": self.adapter,
            "account_ref": self.account_ref,
        }

    @classmethod
    def success(
        cls,
        adapter: str,
        account_ref: str,
        data: dict | None = None,
        request_id: str | None = None,
        raw_ref: str | None = None,
    ) -> "AdapterResult":
        return cls(
            ok=True,
            adapter=adapter,
            account_ref=account_ref,
            request_id=request_id,
            data=data,
            raw_ref=raw_ref,
        )

    @classmethod
    def failure(
        cls,
        adapter: str,
        account_ref: str,
        error_type: AdapterErrorType | str,
        message: str,
        retryable: bool = False,
        risk_level: str = "LOW",
        raw_ref: str | None = None,
    ) -> "AdapterResult":
        return cls(
            ok=False,
            adapter=adapter,
            account_ref=account_ref,
            error_type=error_type.value if isinstance(error_type, AdapterErrorType) else str(error_type),
            retryable=retryable,
            risk_level=risk_level,
            message=message,
            raw_ref=raw_ref,
        )


class AdapterError(Exception):
    """Raised by adapters to signal a classified platform/transport error."""

    def __init__(
        self,
        error_type: AdapterErrorType,
        message: str,
        retryable: bool = False,
        risk_level: str = "LOW",
        raw_ref: str | None = None,
    ):
        self.error_type = error_type
        self.message = message
        self.retryable = retryable
        self.risk_level = risk_level
        self.raw_ref = raw_ref
        super().__init__(f"[{error_type.value}] {message}")


def is_risk_error(error_type: str) -> bool:
    """Whether an adapter error type should trigger risk control / circuit break."""
    return error_type in (
        AdapterErrorType.AUTH_REQUIRED.value,
        AdapterErrorType.RISK_CONTROL.value,
        AdapterErrorType.TOKEN_EXPIRED.value,
    )


class BaseAdapter:
    """Common base for all adapters. Stubs override methods as needed."""

    adapter_type: str = "base"

    def __init__(self, base_url: str | None = None, timeout: int = 30):
        self.base_url = base_url
        self.timeout = timeout

    async def _ok(
        self, account_ref: str, data: dict | None = None, raw_ref: str | None = None
    ) -> AdapterResult:
        return AdapterResult.success(self.adapter_type, account_ref, data, raw_ref=raw_ref)

    async def _fail(
        self,
        account_ref: str,
        error_type: AdapterErrorType,
        message: str,
        retryable: bool = False,
        risk_level: str = "LOW",
        raw_ref: str | None = None,
    ) -> AdapterResult:
        return AdapterResult.failure(
            self.adapter_type, account_ref, error_type, message, retryable, risk_level, raw_ref
        )

    # Default implementations raise NotImplementedError so missing capability is explicit.
    async def health_check(self, account_ref: str) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement health_check")

    async def get_auth_status(self, account_ref: str) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement get_auth_status")

    async def refresh_session(self, account_ref: str) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement refresh_session")

    async def watch_events(self, account_ref: str, cursor: str | None = None) -> AsyncIterator[dict]:
        raise NotImplementedError(f"{self.adapter_type} does not implement watch_events")
        yield  # pragma: no cover - makes this an async generator

    async def list_conversations(self, account_ref: str) -> list[dict]:
        raise NotImplementedError(f"{self.adapter_type} does not implement list_conversations")

    async def get_message_history(
        self, account_ref: str, conversation_id: str, cursor: str | None = None
    ) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement get_message_history")

    async def send_message(
        self,
        account_ref: str,
        conversation_id: str,
        recipient_id: str,
        content: dict,
        idempotency_key: str,
    ) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement send_message")

    async def get_item(self, account_ref: str, item_id: str) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement get_item")

    async def list_items(self, account_ref: str) -> list[dict]:
        raise NotImplementedError(f"{self.adapter_type} does not implement list_items")

    async def publish_item(
        self, account_ref: str, payload: dict, idempotency_key: str
    ) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement publish_item")

    async def update_item(
        self, account_ref: str, item_id: str, payload: dict, idempotency_key: str
    ) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement update_item")

    async def unpublish_item(
        self, account_ref: str, item_id: str, idempotency_key: str
    ) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement unpublish_item")

    async def get_order(self, account_ref: str, order_id: str) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement get_order")

    async def list_orders(self, account_ref: str, cursor: str | None = None) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement list_orders")

    async def confirm_delivery(
        self, account_ref: str, order_id: str, payload: dict, idempotency_key: str
    ) -> dict:
        raise NotImplementedError(f"{self.adapter_type} does not implement confirm_delivery")
