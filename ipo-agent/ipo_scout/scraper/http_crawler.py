from __future__ import annotations

import time
import random

import requests


class HttpCrawlerMixin:
    """Provides requests-based HTTP fetching with rate limiting.

    Mix this into a BaseCrawler subclass that fetches RSS feeds or APIs.
    """

    HEADERS = {
        "User-Agent": "IPO-Scout/0.1 (omkar@bhor.online)",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    def _get(self, url: str, timeout: int = 30, headers: dict | None = None) -> requests.Response:
        """GET a URL with rate limiting. Returns the response."""
        self._delay()
        h = {**self.HEADERS, **(headers or {})}
        resp = requests.get(url, headers=h, timeout=timeout)
        resp.raise_for_status()
        return resp

    def _get_text(self, url: str, timeout: int = 30) -> str:
        """GET and return response text."""
        return self._get(url, timeout).text

    def _get_xml(self, url: str, timeout: int = 30) -> str:
        """GET and return XML content (with Accept header)."""
        return self._get(url, timeout, headers={"Accept": "application/xml,text/xml,*/*"}).text

    def _delay(self) -> None:
        """Rate-limit delay between requests."""
        time.sleep(random.uniform(0.5, 1.5))
