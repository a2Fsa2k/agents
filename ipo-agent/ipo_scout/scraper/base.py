from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class CrawlResult:
    source_name: str
    ipos: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    fetched_at: str = ""

    def __post_init__(self):
        if not self.fetched_at:
            self.fetched_at = datetime.utcnow().isoformat()


class BaseCrawler(ABC):
    """Abstract base for all IPO source crawlers."""

    SOURCE_NAME: str = ""
    URL: str = ""

    @abstractmethod
    async def crawl(self) -> CrawlResult:
        """Fetch and parse IPO listings from the source. Never raises."""
        ...
