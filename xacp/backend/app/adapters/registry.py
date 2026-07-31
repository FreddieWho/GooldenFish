"""Adapter registry: register and resolve adapter instances by type."""

from typing import Dict, Type

from app.adapters.base import BaseAdapter
from app.adapters.goofish import GoofishAdapter
from app.adapters.xianyuapis import XianyuApisAdapter
from app.adapters.browser import BrowserAdapter
from app.adapters.official import OfficialAdapter


class AdapterRegistry:
    """Central registry mapping adapter_type string to adapter class."""

    _adapters: Dict[str, Type[BaseAdapter]] = {}

    @classmethod
    def register(cls, adapter_type: str, adapter_cls: Type[BaseAdapter]) -> None:
        cls._adapters[adapter_type] = adapter_cls

    @classmethod
    def get(cls, adapter_type: str, **kwargs) -> BaseAdapter:
        if adapter_type not in cls._adapters:
            raise KeyError(f"Unknown adapter type: {adapter_type}")
        return cls._adapters[adapter_type](**kwargs)

    @classmethod
    def list_types(cls) -> list[str]:
        return sorted(cls._adapters.keys())

    @classmethod
    def capabilities(cls, adapter_type: str) -> dict:
        """Return capability matrix (which methods are implemented, not stubbed)."""
        inst = cls.get(adapter_type)
        methods = [
            "health_check", "get_auth_status", "refresh_session", "watch_events",
            "list_conversations", "get_message_history", "send_message",
            "get_item", "list_items", "publish_item", "update_item", "unpublish_item",
            "get_order", "list_orders", "confirm_delivery",
        ]
        caps = {}
        for m in methods:
            fn = getattr(inst, m)
            base_fn = getattr(BaseAdapter, m, None)
            # A method is "capable" if it is not the BaseAdapter stub (which raises NotImplementedError)
            caps[m] = fn.__func__ is not base_fn
        return caps


# Register built-in adapters
AdapterRegistry.register("goofish", GoofishAdapter)
AdapterRegistry.register("xianyuapis", XianyuApisAdapter)
AdapterRegistry.register("browser", BrowserAdapter)
AdapterRegistry.register("official", OfficialAdapter)
