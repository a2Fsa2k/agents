from __future__ import annotations

import asyncio
import re

import requests
from bs4 import BeautifulSoup

from ipo_scout.scraper.base import BaseCrawler, CrawlResult
from ipo_scout.scraper.js_crawler import JsCrawlerMixin


class ChittorgarhCrawler(JsCrawlerMixin, BaseCrawler):
    """Crawls Chittorgarh.com for upcoming Indian IPOs that have filed DRHPs."""

    SOURCE_NAME = "chittorgarh"
    URL = "https://www.chittorgarh.com/report/upcoming-ipos-drhp-filed/158/mainboard/"

    async def crawl(self) -> CrawlResult:
        try:
            return await asyncio.wait_for(
                self._crawl_impl(), timeout=120
            )
        except asyncio.TimeoutError:
            return CrawlResult(
                source_name=self.SOURCE_NAME,
                ipos=[],
                errors=["Chittorgarh: crawl timed out after 120s"],
            )

    async def _crawl_impl(self) -> CrawlResult:
        errors = []
        ipos = []
        browser = None

        try:
            browser = await self._browser()
            page = await self._new_page(browser)
            html = await self._navigate(page, self.URL)
            soup = BeautifulSoup(html, "html.parser")

            table = soup.select_one("table.table")
            if not table:
                errors.append("Chittorgarh: no IPO table found on page")
                return CrawlResult(source_name=self.SOURCE_NAME, ipos=[], errors=errors)

            rows = table.find_all("tr")

            for row in rows:
                cells = row.find_all("td")
                # Expect 8+ data columns
                if len(cells) < 5:
                    continue

                company_name = cells[0].get_text(strip=True)
                if not company_name or company_name.lower() in ("", "company name"):
                    continue

                try:
                    ipos.append(self._parse_row(cells, company_name))
                except Exception as e:
                    errors.append(f"Chittorgarh row parse error: {e}")

        except Exception as e:
            errors.append(f"Chittorgarh crawl error: {e}")
        finally:
            if browser:
                await browser.close()

        # ── Post-process: follow detail pages for company info ──
        for ipo in ipos:
            detail_url = ipo.get("source_url", "")
            if not detail_url:
                continue
            try:
                info = self._fetch_detail_info(detail_url)
                ipo.update(info)
            except Exception as e:
                errors.append(f"Chittorgarh detail page failed for {ipo['company_name']}: {e}")

        return CrawlResult(source_name=self.SOURCE_NAME, ipos=ipos, errors=errors)

    def _fetch_detail_info(self, url: str) -> dict:
        """Follow the IPO detail page to extract company website and about text."""
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
            timeout=15,
        )
        soup = BeautifulSoup(resp.text, "html.parser")

        result = {"website_url": "", "about_text": "", "raw_description": ""}

        # Find company website — look for "Visit Website" links
        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True).lower()
            href = a["href"]
            if text == "visit website" and href != "https://ipostatus.kfintech.com/":
                result["website_url"] = href
                break

        # Find "About {Company}" section heading
        about_heading = soup.find(["h2", "h3", "h4"], string=lambda t: t and "about" in t.lower())
        if about_heading:
            sibling = about_heading.find_next(["p", "div"])
            if sibling:
                result["about_text"] = sibling.get_text(strip=True)[:2000]

        # Grab the "What is the X IPO?" section for IPO-specific info
        what_heading = soup.find(["h2", "h3", "h4", "strong"],
                                 string=lambda t: t and "what is" in t.lower() and "ipo" in t.lower())
        if what_heading:
            sibling = what_heading.find_next(["p", "div"])
            if sibling:
                result["raw_description"] = sibling.get_text(strip=True)[:2000]

        return result

    def _parse_row(self, cells, company_name: str) -> dict:
        cells_text = [c.get_text(strip=True) for c in cells]

        # Columns: Company, Offer Type, Sale Type, DRHP Date, SEBI Date, Issue Size, Exchange, Lead Manager
        offer_type = cells_text[1] if len(cells_text) > 1 else ""
        filing_date = cells_text[3] if len(cells_text) > 3 else ""
        issue_text = cells_text[5] if len(cells_text) > 5 else ""
        exchange = cells_text[6] if len(cells_text) > 6 else "BSE/NSE"
        lead_manager = cells_text[7] if len(cells_text) > 7 else ""

        # Parse issue size — format like "OFS: 0.745 cr. shares" or "₹500 Cr"
        issue_size = self._parse_issue_size_cr(issue_text)

        # Link to detail page
        link_el = cells[0].find("a")
        source_url = link_el.get("href", "") if link_el else ""
        if source_url and not source_url.startswith("http"):
            source_url = f"https://www.chittorgarh.com{source_url}"

        return {
            "company_name": company_name,
            "ticker": "",
            "exchange": exchange or "BSE/NSE",
            "country": "IN",
            "source_url": source_url,
            "source_name": self.SOURCE_NAME,
            "filing_date": filing_date,
            "issue_size_cr": issue_size,
            "status": "upcoming",
            "lead_managers": lead_manager,
            "raw_description": f"Offer type: {offer_type}, Issue: {issue_text}, Lead: {lead_manager}",
        }

    def _parse_issue_size_cr(self, text: str) -> float | None:
        """Parse issue size text. Returns approximate crores.

        Handles formats:
        - "Fresh: Rs.295 cr." → 295
        - "₹500 Cr" → 500
        - "OFS: 0.745 cr. shares" → None (OFS-only, no fixed issue size)
        - "Fresh: Rs.295 cr.OFS: 0.6 cr. shares" → 295 (fresh portion)
        """
        if not text:
            return None
        # Prefer "Fresh:" amount as it represents the actual IPO issue size
        fresh_match = re.search(r"Fresh:\s*(?:Rs\.?)?\s*([\d,]+\.?\d*)\s*(?:cr|crore)", text, re.IGNORECASE)
        if fresh_match:
            return float(fresh_match.group(1).replace(",", ""))
        # If only OFS (no fresh issue), return None
        if "OFS" in text.upper():
            return None
        # Generic fallback: find any number followed by Cr/Crore
        cr_match = re.search(r"(?:Rs\.?)?\s*([\d,]+\.?\d*)\s*(?:cr\.?|crore)", text, re.IGNORECASE)
        if cr_match:
            return float(cr_match.group(1).replace(",", ""))
        return None
