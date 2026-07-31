"""XACP Adapters.

Adapter layer isolates third-party reverse-engineering projects behind a
single contract (spec §9.2, §7.3).
"""

from app.adapters.base import (
    XianyuAdapter,
    AdapterResult,
    AdapterError,
    BaseAdapter,
    is_risk_error,
)
from app.adapters.registry import AdapterRegistry
from app.adapters.goofish import GoofishAdapter
from app.adapters.xianyuapis import XianyuApisAdapter
from app.adapters.browser import BrowserAdapter
from app.adapters.official import OfficialAdapter

__all__ = [
    "XianyuAdapter",
    "AdapterResult",
    "AdapterError",
    "BaseAdapter",
    "is_risk_error",
    "AdapterRegistry",
    "GoofishAdapter",
    "XianyuApisAdapter",
    "BrowserAdapter",
    "OfficialAdapter",
]
