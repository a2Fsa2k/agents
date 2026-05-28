from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime, timedelta

import requests
from bs4 import BeautifulSoup

from ipo_scout.config import Config, ConfigError
from ipo_scout.db import Database
from ipo_scout.emailer import IpoEmailer
from ipo_scout.llm import IpoSummarizer
from ipo_scout.scoring import compute_score
from ipo_scout.scraper.sources import ALL_CRAWLERS
from ipo_scout.workflow import build_digest

logger = logging.getLogger("ipo_scout")


def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


async def run_once(config: Config) -> int:
    """Run a single crawl → dedup → enrich → digest → email cycle."""
    start = time.time()
    errors: list[str] = []
    db = Database(config.database.path)

    # ── 1. Crawl all enabled sources ─────────────────────────────────
    all_ipos: list[dict] = []
    enabled = set(config.crawler.enabled_sources)

    for crawler_cls in ALL_CRAWLERS:
        source_name = getattr(crawler_cls, "SOURCE_NAME", "")
        if source_name not in enabled:
            logger.info("Skipping %s (disabled in config)", source_name)
            continue

        logger.info("Crawling %s...", source_name)
        try:
            crawler = crawler_cls()
            result = await crawler.crawl()
            all_ipos.extend(result.ipos)
            errors.extend(result.errors)
            if result.errors:
                logger.warning("Crawl errors for %s: %s", source_name, result.errors)
            else:
                logger.info("  Found %d IPOs from %s", len(result.ipos), source_name)
        except Exception as e:
            msg = f"{source_name}: {e}"
            errors.append(msg)
            logger.error("Crawl failed for %s: %s", source_name, e)

    # ── 2. Dedup + detect changes ────────────────────────────────────
    new_ipos: list[dict] = []
    status_changes: list[dict] = []

    for ipo in all_ipos:
        try:
            # Try inserting as brand new
            new_id = db.insert_new_ipo(ipo)
            if new_id:
                ipo["db_id"] = new_id
                new_ipos.append(ipo)

                # Fetch and store filing text for SEC S-1/F-1 filings
                if filing_url := ipo.get("filing_url"):
                    try:
                        resp = requests.get(
                            filing_url,
                            headers={
                                "User-Agent": "IPO-Scout/0.1 (omkar@bhor.online)",
                                "Accept": "text/plain,*/*",
                            },
                            timeout=30,
                        )
                        resp.raise_for_status()
                        filing_text = resp.text[:500_000]
                        db.upsert_filing(
                            new_id,
                            ipo.get("filing_type", "S-1"),
                            filing_url,
                            filing_text,
                            ipo.get("filing_date"),
                        )
                    except Exception as e:
                        errors.append(f"Filing fetch failed for {ipo['company_name']}: {e}")

                # Fetch company website text for Indian IPOs (LLM enrichment source)
                if ipo.get("source_name") == "chittorgarh":
                    website_text = ipo.get("about_text", "")
                    if website_url := ipo.get("website_url"):
                        try:
                            resp = requests.get(
                                website_url,
                                headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
                                timeout=15,
                            )
                            resp.raise_for_status()
                            soup = BeautifulSoup(resp.text, "html.parser")
                            for tag in soup.find_all(["script", "style", "nav", "header", "footer"]):
                                tag.decompose()
                            page_text = soup.get_text(separator="\n")
                            lines = [l.strip() for l in page_text.split("\n") if l.strip() and len(l.strip()) > 30]
                            website_text += "\n\n" + "\n".join(lines[:30])
                        except Exception as e:
                            errors.append(f"Website fetch failed for {ipo['company_name']}: {e}")

                    if website_text:
                        db.upsert_filing(
                            new_id,
                            "WEBSITE",
                            website_url or ipo.get("source_url", ""),
                            website_text[:100_000],
                        )

            else:
                # Already exists — check if anything changed
                existing_id, changed = db.update_ipo(ipo)
                if changed and existing_id:
                    ipo["db_id"] = existing_id
                    status_changes.append(ipo)
        except Exception as e:
            errors.append(f"DB error for {ipo.get('company_name', '?')}: {e}")

    logger.info("New: %d, Status changes: %d, Total crawled: %d",
                len(new_ipos), len(status_changes), len(all_ipos))

    # ── 3. LLM enrichment for new IPOs that have filing text ─────────
    summarizer = None
    if config.llm.enabled and config.llm.gemini_api_key:
        summarizer = IpoSummarizer(config.llm.gemini_api_key, config.llm.model)
    else:
        logger.info("LLM disabled — skipping enrichment")

    enriched = 0
    for ipo in new_ipos:
        db_id = ipo.get("db_id")
        if not db_id:
            continue

        filing_text = db.get_filing_text(db_id)
        if not filing_text or not summarizer:
            continue

        try:
            result = summarizer.summarize(filing_text, ipo["company_name"])
            db.update_llm_enrichment(db_id, result)
            ipo.update(result)
            enriched += 1
        except Exception as e:
            errors.append(f"LLM failed for {ipo['company_name']}: {e}")

    logger.info("LLM enriched: %d", enriched)

    # ── 4. Check nearing listings ────────────────────────────────────
    nearing = db.get_nearing_listing(within_days=7)

    # ── 5. Build digest — decide whether to email at all ─────────────
    last_digest = db.get_last_digest_time()
    digest = build_digest(
        new_ipos=[{**i, "composite_score": compute_score(i, config.scoring.size_buckets_cr)}
                   for i in new_ipos],
        status_changes=status_changes,
        nearing_listing=nearing,
        last_digest_time=last_digest,
    )

    # If weekly roundup, fetch all IPOs for the table
    if digest.is_weekly:
        all_upcoming = db.get_all_upcoming()
        for ipo in all_upcoming:
            ipo["composite_score"] = compute_score(ipo, config.scoring.size_buckets_cr)
        digest.weekly_all_ipos = all_upcoming

    # ── 6. Email (only if there's something to say) ──────────────────
    notified = 0
    digest_type = ""

    if not digest.has_content:
        logger.info("Nothing changed — skipping email")
    elif not config.email.sendgrid_api_key:
        logger.info("No email configured — would have sent: %s", digest.subject_prefix())
    else:
        try:
            emailer = IpoEmailer(
                api_key=config.email.sendgrid_api_key,
                from_email=config.email.from_email,
                to_email=config.email.to_email,
            )
            msg_id = emailer.send(digest)

            # Mark all relevant IPOs as notified
            ids_to_mark = []
            for ipo in digest.new_ipos + digest.status_changes + digest.nearing_listing:
                if ipo.get("db_id"):
                    ids_to_mark.append(ipo["db_id"])
            if ids_to_mark:
                db.mark_notified(ids_to_mark, msg_id)

            notified = len(ids_to_mark)
            digest_type = "weekly" if digest.is_weekly else "daily"
            db.log_digest(
                digest_type=digest_type,
                new_count=len(digest.new_ipos),
                status_changes=len(digest.status_changes),
                nearing_count=len(digest.nearing_listing),
                total_ipos=len(digest.weekly_all_ipos) if digest.is_weekly else 0,
                notification_id=msg_id,
            )
            logger.info("Email sent (%s): %s", digest_type, digest.subject_prefix())
        except Exception as e:
            errors.append(f"Email send failed: {e}")
            logger.error("Email failed: %s", e)

    # ── 7. Log run ───────────────────────────────────────────────────
    duration = time.time() - start
    db.log_run(
        sources_checked=len([c for c in ALL_CRAWLERS if getattr(c, "SOURCE_NAME", "") in enabled]),
        new_listings=len(new_ipos),
        notifications=notified,
        errors=errors,
        duration_sec=duration,
        digest_type=digest_type,
    )
    db.close()

    logger.info("Run complete: %.1fs, %d new, %d changes, %d notified, digest=%s",
                duration, len(new_ipos), len(status_changes), notified,
                digest_type or "none")

    return 0 if not errors else 1


async def watch_loop(config: Config, interval_hours: int = 24):
    logger.info("Starting IPO Scout watch loop (every %d hours)", interval_hours)
    while True:
        await run_once(config)
        logger.info("Sleeping for %d hours...", interval_hours)
        await asyncio.sleep(interval_hours * 3600)


def main():
    parser = argparse.ArgumentParser(
        description="IPO Scout — monitor upcoming IPOs across markets",
    )
    parser.add_argument("--run-once", action="store_true", help="Run once and exit")
    parser.add_argument("--watch", type=int, default=0, metavar="HOURS",
                        help="Run in watch loop with given interval in hours (default 24)")
    parser.add_argument("--config", default="", help="Path to config.toml")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose logging")
    args = parser.parse_args()

    setup_logging(args.verbose)

    try:
        cfg = Config.from_toml(args.config or None)
        cfg.validate()
    except ConfigError as e:
        logger.error("Config error: %s", e)
        sys.exit(1)

    if args.watch:
        asyncio.run(watch_loop(cfg, interval_hours=args.watch))
    else:
        sys.exit(asyncio.run(run_once(cfg)))


if __name__ == "__main__":
    main()
