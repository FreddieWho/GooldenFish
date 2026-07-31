"""Official API adapter (placeholder). Reserved for future official Xianyu API."""

from app.adapters.base import BaseAdapter


class OfficialAdapter(BaseAdapter):
    """Placeholder adapter for the future official Xianyu API (spec §7.3, §9.2)."""

    adapter_type = "official"

    def __init__(self, base_url: str | None = None, timeout: int = 30, app_key: str | None = None):
        super().__init__(base_url, timeout)
        self.app_key = app_key
