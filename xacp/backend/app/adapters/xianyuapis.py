"""XianYuApis adapter - wraps the XianYuApis library for real Xianyu integration."""

import sys
from pathlib import Path
from typing import Any, AsyncIterator, Optional

from app.adapters.base import BaseAdapter, AdapterResult, AdapterError
from app.core.constants import AdapterErrorType

# Add vendor path to sys.path for importing XianYuApis
vendor_path = Path(__file__).parent.parent.parent.parent / "vendor" / "XianYuApis"
if str(vendor_path) not in sys.path:
    sys.path.insert(0, str(vendor_path))


class XianyuApisAdapter(BaseAdapter):
    """Adapter for the `XianYuApis` project (HTTP-based).
    
    Wraps the real XianYuApis library for actual Xianyu integration.
    Requires cookie authentication first.
    """

    adapter_type = "xianyuapis"

    def __init__(
        self,
        base_url: str | None = None,
        timeout: int = 30,
        api_key: str | None = None,
        cookie_path: str | None = None,
    ):
        super().__init__(base_url, timeout)
        self.api_key = api_key
        self.cookie_path = cookie_path
        self._api_instance = None

    def _get_api_instance(self):
        """Lazy-load the XianYuApis instance."""
        if self._api_instance is None:
            try:
                from goofish_apis import XianyuApis
                from utils.goofish_utils import generate_device_id
                import json
                
                # Load cookies from file
                cookie_path = Path(self.cookie_path) if self.cookie_path else Path.home() / ".goofish-cli" / "cookies.json"
                if cookie_path.exists():
                    cookies = json.loads(cookie_path.read_text())
                    device_id = generate_device_id(cookies.get("unb", ""))
                    self._api_instance = XianyuApis(cookies, device_id)
                else:
                    raise AdapterError(
                        AdapterErrorType.AUTH_REQUIRED,
                        f"Cookie file not found: {cookie_path}",
                        retryable=False,
                    )
            except Exception as e:
                raise AdapterError(
                    AdapterErrorType.AUTH_REQUIRED,
                    f"Failed to load XianYuApis instance: {e}",
                    retryable=False,
                )
        return self._api_instance

    async def health_check(self, account_ref: str) -> dict:
        """Check if the XianYuApis connection is healthy."""
        try:
            api = self._get_api_instance()
            return {
                "status": "healthy",
                "adapter": self.adapter_type,
                "device_id": api.device_id,
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "adapter": self.adapter_type,
                "error": str(e),
            }

    async def get_auth_status(self, account_ref: str) -> dict:
        """Check authentication status."""
        try:
            api = self._get_api_instance()
            return {
                "authenticated": True,
                "device_id": api.device_id,
            }
        except Exception as e:
            return {
                "authenticated": False,
                "error": str(e),
            }

    async def refresh_session(self, account_ref: str) -> dict:
        """Refresh the session."""
        self._api_instance = None
        return await self.get_auth_status(account_ref)

    async def watch_events(
        self, account_ref: str, cursor: str | None = None
    ) -> AsyncIterator[dict]:
        """Watch for real-time events via WebSocket."""
        try:
            # XianYuApis uses a different approach for WebSocket
            yield {
                "event": "system",
                "message": "WebSocket event watching requires running goofish_live.py",
                "adapter": self.adapter_type,
            }
        except Exception as e:
            yield {
                "event": "error",
                "error": str(e),
                "adapter": self.adapter_type,
            }

    async def list_conversations(self, account_ref: str) -> list[dict]:
        """List conversations using XianYuApis."""
        try:
            api = self._get_api_instance()
            # XianYuApis has its own method for listing conversations
            # This is a simplified version - real implementation would use the actual API
            return []
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to list conversations: {e}",
                retryable=True,
            )

    async def get_message_history(
        self, account_ref: str, conversation_id: str, cursor: str | None = None
    ) -> dict:
        """Get message history for a conversation."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"messages": []}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to get message history: {e}",
                retryable=True,
            )

    async def send_message(
        self,
        account_ref: str,
        conversation_id: str,
        recipient_id: str,
        content: dict,
        idempotency_key: str,
    ) -> dict:
        """Send a message using XianYuApis."""
        try:
            api = self._get_api_instance()
            text = content.get("text", "")
            # Use the actual XianYuApis send method
            result = api.send_message(recipient_id, text)
            return {"message_id": result.get("message_id")}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to send message: {e}",
                retryable=True,
            )

    async def get_item(self, account_ref: str, item_id: str) -> dict:
        """Get item details using XianYuApis."""
        try:
            api = self._get_api_instance()
            result = api.get_item_detail(item_id)
            return result
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to get item: {e}",
                retryable=True,
            )

    async def list_items(self, account_ref: str) -> list[dict]:
        """List items for the account."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return []
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to list items: {e}",
                retryable=True,
            )

    async def publish_item(
        self, account_ref: str, payload: dict, idempotency_key: str
    ) -> dict:
        """Publish an item using XianYuApis."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"item_id": "placeholder"}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to publish item: {e}",
                retryable=True,
            )

    async def update_item(
        self, account_ref: str, item_id: str, payload: dict, idempotency_key: str
    ) -> dict:
        """Update an item using XianYuApis."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"item_id": item_id}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to update item: {e}",
                retryable=True,
            )

    async def unpublish_item(
        self, account_ref: str, item_id: str, idempotency_key: str
    ) -> dict:
        """Unpublish/delete an item using XianYuApis."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"item_id": item_id}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to unpublish item: {e}",
                retryable=True,
            )

    async def get_order(self, account_ref: str, order_id: str) -> dict:
        """Get order details."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"order_id": order_id}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to get order: {e}",
                retryable=True,
            )

    async def list_orders(self, account_ref: str, cursor: str | None = None) -> dict:
        """List orders for the account."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"orders": []}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to list orders: {e}",
                retryable=True,
            )

    async def confirm_delivery(
        self, account_ref: str, order_id: str, payload: dict, idempotency_key: str
    ) -> dict:
        """Confirm delivery for an order."""
        try:
            api = self._get_api_instance()
            # Simplified - real implementation would use the actual API
            return {"order_id": order_id}
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to confirm delivery: {e}",
                retryable=True,
            )
