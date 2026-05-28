from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib
except ImportError:
    import tomli as tomllib


class ConfigError(Exception):
    """Raised when config is missing or invalid."""


@dataclass
class CrawlerConfig:
    headless: bool = True
    request_delay_sec: int = 5
    timeout_sec: int = 30
    enabled_sources: list[str] = field(default_factory=lambda: [
        "chittorgarh", "sec_edgar",
    ])
    user_agents: list[str] = field(default_factory=lambda: [
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    ])


@dataclass
class EmailConfig:
    from_email: str = ""
    to_email: str = ""       # comma-separated for multiple recipients
    sendgrid_api_key: str = ""


@dataclass
class LlmConfig:
    gemini_api_key: str = ""
    model: str = "gemini-2.5-flash-lite"
    enabled: bool = True


@dataclass
class DatabaseConfig:
    path: str = ""


@dataclass
class ScoringConfig:
    size_buckets_cr: list[float] = field(default_factory=lambda: [500.0, 2000.0, 5000.0])


@dataclass
class Config:
    email: EmailConfig = field(default_factory=EmailConfig)
    llm: LlmConfig = field(default_factory=LlmConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    crawler: CrawlerConfig = field(default_factory=CrawlerConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)

    PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent

    @classmethod
    def from_toml(cls, path: str | None = None) -> Config:
        if path is None:
            path = str(cls.PROJECT_ROOT / "config.toml")

        if not os.path.exists(path):
            raise ConfigError(f"Config file not found: {path}")

        with open(path, "rb") as f:
            data = tomllib.load(f)

        cfg = cls()

        # Email — config file takes priority, then env var
        email = data.get("email", {})
        cfg.email.from_email = email.get("from", "") or os.environ.get("IPO_FROM_EMAIL", "")
        cfg.email.to_email = email.get("to", "") or os.environ.get("IPO_TO_EMAIL", "")
        cfg.email.sendgrid_api_key = (
            email.get("sendgrid_api_key", "")
            or os.environ.get("SENDGRID_API_KEY", "")
        )

        # LLM — config file takes priority, then env var
        llm = data.get("llm", {})
        cfg.llm.gemini_api_key = (
            llm.get("gemini_api_key", "")
            or os.environ.get("GEMINI_API_KEY", "")
        )
        cfg.llm.model = llm.get("model", cfg.llm.model)
        cfg.llm.enabled = llm.get("enabled", True)

        # Database
        db = data.get("database", {})
        db_path = db.get("path", "")
        cfg.database.path = db_path or str(cfg.PROJECT_ROOT / "data" / "ipo_scout.db")

        # Crawler
        crawler = data.get("crawler", {})
        cfg.crawler.headless = crawler.get("headless", True)
        cfg.crawler.request_delay_sec = crawler.get("request_delay_sec", 5)
        cfg.crawler.timeout_sec = crawler.get("timeout_sec", 30)
        if "enabled_sources" in crawler:
            cfg.crawler.enabled_sources = crawler["enabled_sources"]

        # Scoring
        scoring = data.get("scoring", {})
        if "size_buckets_cr" in scoring:
            cfg.scoring.size_buckets_cr = scoring["size_buckets_cr"]

        return cfg

    def validate(self) -> None:
        """Raise ConfigError if required fields are missing."""
        missing = []
        # Email is optional — only validate it if the user intends to send
        if self.email.sendgrid_api_key and not self.email.from_email:
            missing.append("email.from (required when sendgrid_api_key is set)")
        if self.email.sendgrid_api_key and not self.email.to_email:
            missing.append("email.to (required when sendgrid_api_key is set)")
        if self.llm.enabled and not self.llm.gemini_api_key:
            missing.append("llm.gemini_api_key or GEMINI_API_KEY env var")
        if not self.database.path:
            missing.append("database.path")
        if missing:
            raise ConfigError(f"Missing required config: {', '.join(missing)}")
