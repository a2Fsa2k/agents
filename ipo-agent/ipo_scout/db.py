from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta


class Database:
    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._create_tables()

    def _create_tables(self):
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS ipos (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name    TEXT NOT NULL,
                ticker          TEXT,
                exchange        TEXT NOT NULL,
                country         TEXT NOT NULL,
                source_url      TEXT NOT NULL,
                source_name     TEXT NOT NULL,
                filing_date     TEXT,
                listing_date    TEXT,
                price_band_low  REAL,
                price_band_high REAL,
                issue_size_cr   REAL,
                lot_size        INTEGER,
                status          TEXT NOT NULL DEFAULT 'upcoming',
                sector          TEXT,
                raw_description TEXT,
                lead_managers   TEXT,
                llm_summary     TEXT,
                llm_risk_score  INTEGER,
                llm_interest_score INTEGER,
                llm_enriched_at TEXT,
                first_seen_at   TEXT NOT NULL DEFAULT (datetime('now')),
                last_updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                notified_at     TEXT,
                notification_id TEXT,
                UNIQUE(company_name, exchange, source_url)
            );

            CREATE TABLE IF NOT EXISTS filings (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                ipo_id          INTEGER REFERENCES ipos(id),
                filing_type     TEXT NOT NULL,
                filing_url      TEXT NOT NULL,
                filing_text     TEXT,
                filed_at        TEXT,
                fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(ipo_id, filing_type, filing_url)
            );

            CREATE TABLE IF NOT EXISTS run_log (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at          TEXT NOT NULL DEFAULT (datetime('now')),
                sources_checked INTEGER DEFAULT 0,
                new_listings    INTEGER DEFAULT 0,
                notifications   INTEGER DEFAULT 0,
                digest_type     TEXT,
                errors          TEXT,
                duration_sec    REAL
            );

            CREATE TABLE IF NOT EXISTS digest_log (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                sent_at         TEXT NOT NULL DEFAULT (datetime('now')),
                digest_type     TEXT NOT NULL,
                new_count       INTEGER DEFAULT 0,
                status_changes  INTEGER DEFAULT 0,
                nearing_count   INTEGER DEFAULT 0,
                total_ipos      INTEGER DEFAULT 0,
                notification_id TEXT
            );
        """)
        self.conn.commit()

    # ─── INSERT / UPDATE ─────────────────────────────────────────────

    def insert_new_ipo(self, ipo: dict) -> int | None:
        """Insert a brand-new IPO. Returns id or None if it already exists."""
        now = datetime.utcnow().isoformat()
        defaults = {
            "ticker": None, "filing_date": None, "listing_date": None,
            "price_band_low": None, "price_band_high": None,
            "issue_size_cr": None, "lot_size": None, "sector": None,
            "raw_description": None, "lead_managers": None,
            "status": "upcoming",
        }
        params = {**defaults, **ipo, "last_updated_at": now}

        try:
            cursor = self.conn.execute("""
                INSERT INTO ipos (
                    company_name, ticker, exchange, country, source_url, source_name,
                    filing_date, listing_date, price_band_low, price_band_high,
                    issue_size_cr, lot_size, status, sector, raw_description,
                    lead_managers, last_updated_at
                ) VALUES (
                    :company_name, :ticker, :exchange, :country, :source_url, :source_name,
                    :filing_date, :listing_date, :price_band_low, :price_band_high,
                    :issue_size_cr, :lot_size, :status, :sector, :raw_description,
                    :lead_managers, :last_updated_at
                )
            """, params)
            self.conn.commit()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None

    def update_ipo(self, ipo: dict) -> tuple[int | None, bool]:
        """Update an existing IPO. Returns (id, status_changed).

        Matches by the unique key (company_name, exchange, source_url).
        status_changed is True if the status field differs from what's in the DB.
        """
        now = datetime.utcnow().isoformat()
        new_status = ipo.get("status", "")

        # Find existing
        cursor = self.conn.execute("""
            SELECT id, status FROM ipos
            WHERE company_name = ? AND exchange = ? AND source_url = ?
        """, (ipo.get("company_name", ""), ipo.get("exchange", ""), ipo.get("source_url", "")))
        row = cursor.fetchone()
        if not row:
            return None, False

        ipo_id = row["id"]
        old_status = row["status"]
        status_changed = bool(new_status) and new_status != old_status

        # Update mutable fields
        self.conn.execute("""
            UPDATE ipos SET
                ticker          = COALESCE(?, ticker),
                filing_date     = COALESCE(?, filing_date),
                listing_date    = COALESCE(?, listing_date),
                price_band_low  = COALESCE(?, price_band_low),
                price_band_high = COALESCE(?, price_band_high),
                issue_size_cr   = COALESCE(?, issue_size_cr),
                lot_size        = COALESCE(?, lot_size),
                status          = COALESCE(?, status),
                sector          = COALESCE(?, sector),
                raw_description = COALESCE(?, raw_description),
                lead_managers   = COALESCE(?, lead_managers),
                last_updated_at = ?
            WHERE id = ?
        """, (
            ipo.get("ticker"), ipo.get("filing_date"), ipo.get("listing_date"),
            ipo.get("price_band_low"), ipo.get("price_band_high"),
            ipo.get("issue_size_cr"), ipo.get("lot_size"),
            ipo.get("status"), ipo.get("sector"),
            ipo.get("raw_description"), ipo.get("lead_managers"),
            now, ipo_id,
        ))
        self.conn.commit()
        return ipo_id, status_changed

    # ─── QUERIES ──────────────────────────────────────────────────────

    def get_unnotified_ipos(self) -> list[dict]:
        cursor = self.conn.execute("""
            SELECT * FROM ipos WHERE notified_at IS NULL ORDER BY first_seen_at DESC
        """)
        return [dict(row) for row in cursor.fetchall()]

    def get_nearing_listing(self, within_days: int = 7) -> list[dict]:
        """IPOs with listing_date within the next N days, not yet notified."""
        cutoff = (datetime.utcnow() + timedelta(days=within_days)).isoformat()
        cursor = self.conn.execute("""
            SELECT * FROM ipos
            WHERE listing_date IS NOT NULL
              AND listing_date <= ?
              AND listing_date >= datetime('now')
              AND notified_at IS NULL
            ORDER BY listing_date ASC
        """, (cutoff,))
        return [dict(row) for row in cursor.fetchall()]

    def get_status_changes_since(self, since: str | None = None) -> list[dict]:
        """IPOs whose status changed recently. Uses run_log timestamps."""
        if since is None:
            since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
        cursor = self.conn.execute("""
            SELECT * FROM ipos
            WHERE last_updated_at >= ?
              AND first_seen_at < last_updated_at  /* not brand-new */
              AND notified_at IS NULL
            ORDER BY last_updated_at DESC
        """, (since,))
        return [dict(row) for row in cursor.fetchall()]

    def get_last_digest_time(self) -> datetime | None:
        """When was the last digest email sent?"""
        cursor = self.conn.execute(
            "SELECT sent_at FROM digest_log ORDER BY sent_at DESC LIMIT 1"
        )
        row = cursor.fetchone()
        if row:
            return datetime.fromisoformat(row["sent_at"])
        return None

    def get_all_upcoming(self) -> list[dict]:
        """All upcoming IPOs for weekly roundup."""
        cursor = self.conn.execute("""
            SELECT * FROM ipos
            WHERE status IN ('upcoming', 'open')
            ORDER BY
                CASE WHEN listing_date IS NOT NULL THEN 0 ELSE 1 END,
                listing_date ASC
        """)
        return [dict(row) for row in cursor.fetchall()]

    # ─── NOTIFICATIONS ──────────────────────────────────────────────

    def mark_notified(self, ipo_ids: list[int], notification_id: str = "") -> None:
        now = datetime.utcnow().isoformat()
        placeholders = ",".join("?" for _ in ipo_ids)
        self.conn.execute(
            f"UPDATE ipos SET notified_at = ?, notification_id = ? WHERE id IN ({placeholders})",
            (now, notification_id, *ipo_ids),
        )
        self.conn.commit()

    def log_digest(self, digest_type: str, new_count: int, status_changes: int,
                   nearing_count: int, total_ipos: int, notification_id: str = "") -> None:
        self.conn.execute("""
            INSERT INTO digest_log (digest_type, new_count, status_changes,
                                    nearing_count, total_ipos, notification_id)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (digest_type, new_count, status_changes, nearing_count, total_ipos, notification_id))
        self.conn.commit()

    # ─── LLM ──────────────────────────────────────────────────────────

    def update_llm_enrichment(self, ipo_id: int, result: dict) -> None:
        now = datetime.utcnow().isoformat()
        self.conn.execute("""
            UPDATE ipos SET
                llm_summary = :summary,
                llm_risk_score = :risk_score,
                llm_interest_score = :interest_score,
                sector = COALESCE(:sector, sector),
                llm_enriched_at = :now
            WHERE id = :ipo_id
        """, {
            "summary": result.get("summary"),
            "risk_score": result.get("risk_score"),
            "interest_score": result.get("interest_score"),
            "sector": result.get("sector"),
            "now": now,
            "ipo_id": ipo_id,
        })
        self.conn.commit()

    def upsert_filing(self, ipo_id: int, filing_type: str, filing_url: str,
                      filing_text: str | None = None, filed_at: str | None = None) -> None:
        self.conn.execute("""
            INSERT INTO filings (ipo_id, filing_type, filing_url, filing_text, filed_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(ipo_id, filing_type, filing_url) DO UPDATE SET
                filing_text = COALESCE(?, filing_text),
                filed_at = COALESCE(?, filed_at)
        """, (ipo_id, filing_type, filing_url, filing_text, filed_at, filing_text, filed_at))
        self.conn.commit()

    def get_filing_text(self, ipo_id: int) -> str | None:
        cursor = self.conn.execute("""
            SELECT filing_text FROM filings
            WHERE ipo_id = ? AND filing_text IS NOT NULL
            ORDER BY filed_at DESC LIMIT 1
        """, (ipo_id,))
        row = cursor.fetchone()
        return row["filing_text"] if row else None

    def get_needs_enrichment(self) -> list[dict]:
        cursor = self.conn.execute("""
            SELECT DISTINCT i.* FROM ipos i
            JOIN filings f ON f.ipo_id = i.id
            WHERE i.llm_enriched_at IS NULL AND f.filing_text IS NOT NULL
        """)
        return [dict(row) for row in cursor.fetchall()]

    # ─── RUN LOGGING ─────────────────────────────────────────────────

    def log_run(self, sources_checked: int, new_listings: int,
                notifications: int, errors: list[str], duration_sec: float,
                digest_type: str = "") -> None:
        self.conn.execute("""
            INSERT INTO run_log (sources_checked, new_listings, notifications, digest_type, errors, duration_sec)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (sources_checked, new_listings, notifications,
              digest_type or None,
              json.dumps(errors) if errors else None, duration_sec))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
