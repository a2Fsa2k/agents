from __future__ import annotations

import re
from datetime import datetime

import feedparser

from ipo_scout.scraper.base import BaseCrawler, CrawlResult
from ipo_scout.scraper.http_crawler import HttpCrawlerMixin


class SecEdgarCrawler(HttpCrawlerMixin, BaseCrawler):
    """Crawls SEC EDGAR RSS feed for new S-1 / F-1 filings."""

    SOURCE_NAME = "sec_edgar"
    RSS_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=S-1&company=&dateb=&owner=include&start=0&count=100&output=atom"

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self._sec_headers = {
            "User-Agent": "IPO-Scout/0.1 (omkar@bhor.online)",
            "Accept": "application/atom+xml,application/xml",
        }

    async def crawl(self) -> CrawlResult:
        errors = []
        ipos = []

        try:
            raw = self._get_xml(self.RSS_URL, timeout=self.timeout)
            feed = feedparser.parse(raw)

            for entry in feed.entries:
                try:
                    ipo = self._parse_entry(entry)
                    if ipo:
                        ipos.append(ipo)
                except Exception as e:
                    errors.append(f"SEC parse error: {e}")

        except Exception as e:
            errors.append(f"SEC crawl error: {e}")

        return CrawlResult(
            source_name=self.SOURCE_NAME,
            ipos=ipos,
            errors=errors,
        )

    def _parse_entry(self, entry: dict) -> dict | None:
        """Parse an RSS entry into an IPO dict."""

        # Skip amendments (S-1/A) — only care about initial filings
        filing_type = self._extract_filing_type(entry.get("title", ""))
        if not filing_type:
            return None

        company_name = self._clean_company_name(entry.get("title", ""))
        if not company_name:
            return None

        summary = entry.get("summary", "")
        cik = self._extract_cik(summary)
        sic = self._extract_sic(summary)
        filing_date = self._parse_date(entry)

        # Build the filing detail URL
        href = ""
        for link in entry.get("links", []):
            if link.get("rel") == "alternate":
                href = link.get("href", "")
                break

        # Construct the complete submission text file URL from the detail page
        txt_url = self._build_txt_url(href)

        return {
            "company_name": company_name,
            "ticker": cik,  # CIK as identifier; actual ticker may be in the filing
            "exchange": "NASDAQ/NYSE",
            "country": "US",
            "source_url": href,
            "source_name": self.SOURCE_NAME,
            "filing_date": filing_date,
            "status": "upcoming",
            "sector": sic,  # SIC code as sector placeholder
            "raw_description": summary[:500] if summary else "",
            "filing_url": txt_url,
            "filing_type": filing_type,
        }

    def _build_txt_url(self, href: str) -> str | None:
        """Convert a filing detail page URL to the complete submission text URL."""
        if not href:
            return None
        if href.startswith("http"):
            base = href
        else:
            base = f"https://www.sec.gov{href}"
        return base.replace("-index.htm", ".txt").replace("-index.html", ".txt")

    def _extract_filing_type(self, title: str) -> str | None:
        """Extract filing type from RSS entry title. Returns 'S-1', 'F-1', or None."""
        title_upper = title.upper()
        if "/A" in title_upper:
            return None  # Skip amendments
        if "S-1" in title_upper or "S 1" in title_upper:
            return "S-1"
        if "F-1" in title_upper or "F 1" in title_upper:
            return "F-1"
        return None

    def _clean_company_name(self, title: str) -> str | None:
        """Extract company name from title like 'S-1 - COMPANY XYZ (CIK) (Filer)'."""
        # Strip leading filing type prefix like "S-1 - " or "F-1 - "
        name = re.sub(r"^[SF]-1\s*[-–—]\s*", "", title, flags=re.IGNORECASE)
        # Strip trailing identifiers like (0001307579) (Filer)
        name = re.sub(r"\s*\(\d+\)\s*\(Filer\).*$", "", name)
        name = re.sub(r"\s*\(Filing\).*$", "", name)
        # Remove any other parentheticals at the end
        name = re.sub(r"\s*\([^)]*\)\s*$", "", name)
        name = name.strip()
        if not name or len(name) < 2:
            return None
        return name

    def _extract_cik(self, summary: str) -> str | None:
        m = re.search(r"CIK:\s*(\d+)", summary)
        return m.group(1) if m else None

    def _extract_sic(self, summary: str) -> str | None:
        m = re.search(r"SIC:\s*(\d+)", summary)
        return m.group(1) if m else None

    def _parse_date(self, entry: dict) -> str | None:
        try:
            struct = entry.get("updated_parsed")
            if struct:
                return f"{struct.tm_year:04d}-{struct.tm_mon:02d}-{struct.tm_mday:02d}"
            return None
        except Exception:
            return None
