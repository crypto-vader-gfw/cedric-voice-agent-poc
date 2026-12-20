"""Headless Chromium backend: the same code runs locally (installed Chrome) and in Docker."""

from __future__ import annotations

from pathlib import Path

from playwright.async_api import Browser, BrowserContext, CDPSession, Page, Playwright, async_playwright

from agent.config import Settings

OVERLAY_JS = (Path(__file__).parent / "overlay.js").read_text(encoding="utf-8")


class ChromiumBackend:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self.page: Page | None = None

    async def start(self) -> Page:
        s = self.settings
        self._pw = await async_playwright().start()
        args = ["--disable-gpu", "--disable-dev-shm-usage"]
        if s.browser_channel == "chromium":  # container
            args.append("--no-sandbox")
        self._browser = await self._pw.chromium.launch(
            channel=s.browser_channel, headless=s.browser_headless, args=args
        )
        self._context = await self._browser.new_context(
            viewport={"width": s.video_width, "height": s.video_height},
            device_scale_factor=1,
            locale="en-US",
        )
        await self._context.add_init_script(OVERLAY_JS)
        self.page = await self._context.new_page()
        return self.page

    async def cdp_session(self) -> CDPSession:
        assert self._context and self.page, "start() first"
        return await self._context.new_cdp_session(self.page)

    @property
    def connected(self) -> bool:
        return bool(self._browser and self._browser.is_connected())

    async def close(self) -> None:
        for closer in (self._context, self._browser):
            try:
                if closer:
                    await closer.close()
            except Exception:
                pass
        if self._pw:
            await self._pw.stop()
        self._pw = self._browser = self._context = self.page = None
