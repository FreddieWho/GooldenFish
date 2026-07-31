"""Browser adapter (stub). Real implementation drives a Playwright/Chrome profile."""

from app.adapters.base import BaseAdapter


class BrowserAdapter(BaseAdapter):
    """Adapter that drives a real browser profile for Xianyu. Stub only (spec §7.3, §9.2)."""

    adapter_type = "browser"

    def __init__(
        self,
        base_url: str | None = None,
        timeout: int = 30,
        profile_path: str | None = None,
        headless: bool = True,
    ):
        super().__init__(base_url, timeout)
        self.profile_path = profile_path
        self.headless = headless
