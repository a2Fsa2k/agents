from __future__ import annotations

import os

from playwright.async_api import async_playwright


class JsCrawlerMixin:
    """Playwright-based crawler for JS-heavy sites.

    Mix this into a BaseCrawler subclass for sites that need a real browser.
    """

    HEADLESS: bool = True

    async def _browser(self):
        p = await async_playwright().__aenter__()
        browser = await p.chromium.launch(
            headless=self.HEADLESS,
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        return browser

    async def _new_page(self, browser):
        ctx = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
        )
        page = await ctx.new_page()
        page.set_default_timeout(30000)
        return page

    async def _navigate(self, page, url: str, timeout: int = 30000) -> str:
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            await page.wait_for_timeout(3000)
        except Exception:
            # If navigation times out or fails, try to salvage the page content
            pass
        return await page.content()
