"""Goofish CLI adapter - wraps the goofish-cli library for real Xianyu integration."""

import sys
from pathlib import Path
from typing import Any, AsyncIterator, Optional

from app.adapters.base import BaseAdapter, AdapterResult, AdapterError
from app.core.constants import AdapterErrorType

# Add vendor path to sys.path for importing goofish-cli
vendor_path = Path(__file__).parent.parent.parent.parent / "vendor" / "goofish-cli" / "src"
if str(vendor_path) not in sys.path:
    sys.path.insert(0, str(vendor_path))


class GoofishAdapter(BaseAdapter):
    """Adapter for the `goofish-cli` reverse-engineering project.
    
    Wraps the real goofish-cli library for actual Xianyu integration.
    Requires cookie authentication via `goofish auth login` first.
    """

    adapter_type = "goofish"

    def __init__(
        self,
        base_url: str | None = None,
        timeout: int = 30,
        cli_path: str | None = None,
        cookie_path: str | None = None,
    ):
        super().__init__(base_url, timeout)
        self.cli_path = cli_path
        self.cookie_path = cookie_path
        self._session = None

    def _get_session(self):
        """Lazy-load the goofish-cli session."""
        if self._session is None:
            try:
                from goofish_cli.core.session import Session
                self._session = Session.load(self.cookie_path)
            except Exception as e:
                raise AdapterError(
                    AdapterErrorType.AUTH_REQUIRED,
                    f"Failed to load goofish session: {e}",
                    retryable=False,
                )
        return self._session

    async def health_check(self, account_ref: str) -> dict:
        """Check if the goofish-cli connection is healthy."""
        try:
            session = self._get_session()
            return {
                "status": "healthy",
                "adapter": self.adapter_type,
                "unb": session.unb,
                "tracknick": session.tracknick,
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
            session = self._get_session()
            return {
                "authenticated": True,
                "unb": session.unb,
                "tracknick": session.tracknick,
                "device_id": session.device_id,
            }
        except Exception as e:
            return {
                "authenticated": False,
                "error": str(e),
            }

    async def refresh_session(self, account_ref: str) -> dict:
        """Refresh the session (re-load cookies)."""
        self._session = None
        return await self.get_auth_status(account_ref)

    async def watch_events(
        self, account_ref: str, cursor: str | None = None
    ) -> AsyncIterator[dict]:
        """Watch for real-time events via WebSocket."""
        try:
            from goofish_cli.core.ws import watch_messages
            session = self._get_session()
            
            # This is a synchronous generator in goofish-cli, we need to adapt it
            # For now, yield a placeholder indicating WebSocket support
            yield {
                "event": "system",
                "message": "WebSocket event watching requires running goofish-cli message watch command",
                "adapter": self.adapter_type,
            }
        except Exception as e:
            yield {
                "event": "error",
                "error": str(e),
                "adapter": self.adapter_type,
            }

    async def list_conversations(self, account_ref: str) -> list[dict]:
        """List conversations using goofish-cli."""
        try:
            session = self._get_session()
            # Use the mtop API to list conversations
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.im.conversation.list",
                data={},
                version="1.0",
            )
            return result.get("data", {}).get("conversations", [])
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
            session = self._get_session()
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.im.message.list",
                data={"conversationId": conversation_id},
                version="1.0",
            )
            return result.get("data", {})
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
        """Send a message using goofish-cli."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            
            text = content.get("text", "")
            result = call(
                session.http,
                api="mtop.taobao.idle.im.message.send",
                data={
                    "conversationId": conversation_id,
                    "toUserId": recipient_id,
                    "content": text,
                    "contentType": "text",
                },
                version="1.0",
                write=True,
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to send message: {e}",
                retryable=True,
            )

    async def get_item(self, account_ref: str, item_id: str) -> dict:
        """Get item details using goofish-cli."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.pc.detail",
                data={"itemId": item_id},
                version="1.0",
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to get item: {e}",
                retryable=True,
            )

    async def list_items(self, account_ref: str) -> list[dict]:
        """List items for the account."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.pc.item.list",
                data={},
                version="1.0",
            )
            return result.get("data", {}).get("items", [])
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to list items: {e}",
                retryable=True,
            )

    async def publish_item(
        self, account_ref: str, payload: dict, idempotency_key: str
    ) -> dict:
        """Publish an item using goofish-cli."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.pc.publish",
                data=payload,
                version="1.0",
                write=True,
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to publish item: {e}",
                retryable=True,
            )

    async def update_item(
        self, account_ref: str, item_id: str, payload: dict, idempotency_key: str
    ) -> dict:
        """Update an item using goofish-cli."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            payload["itemId"] = item_id
            result = call(
                session.http,
                api="mtop.taobao.idle.pc.item.update",
                data=payload,
                version="1.0",
                write=True,
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to update item: {e}",
                retryable=True,
            )

    async def unpublish_item(
        self, account_ref: str, item_id: str, idempotency_key: str
    ) -> dict:
        """Unpublish/delete an item using goofish-cli."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.pc.item.delete",
                data={"itemId": item_id},
                version="1.0",
                write=True,
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to unpublish item: {e}",
                retryable=True,
            )

    async def get_order(self, account_ref: str, order_id: str) -> dict:
        """Get order details."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            result = call(
                session.http,
                api="mtop.taobao.idle.order.detail",
                data={"orderId": order_id},
                version="1.0",
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to get order: {e}",
                retryable=True,
            )

    async def list_orders(self, account_ref: str, cursor: str | None = None) -> dict:
        """List orders for the account."""
        try:
            session = self._get_session()
            from goofish_cli.core.mtop import call
            data = {}
            if cursor:
                data["cursor"] = cursor
            result = call(
                session.http,
                api="mtop.taobao.idle.order.list",
                data=data,
                version="1.0",
            )
            return result.get("data", {})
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
            session = self._get_session()
            from goofish_cli.core.mtop import call
            payload["orderId"] = order_id
            result = call(
                session.http,
                api="mtop.taobao.idle.order.confirm.delivery",
                data=payload,
                version="1.0",
                write=True,
            )
            return result.get("data", {})
        except Exception as e:
            raise AdapterError(
                AdapterErrorType.PLATFORM_ERROR,
                f"Failed to confirm delivery: {e}",
                retryable=True,
            )
