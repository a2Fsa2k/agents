from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable


@dataclass
class Digest:
    """What to include in the next email — empty means skip sending."""

    new_ipos: list[dict] = field(default_factory=list)
    status_changes: list[dict] = field(default_factory=list)
    nearing_listing: list[dict] = field(default_factory=list)
    is_weekly: bool = False
    weekly_all_ipos: list[dict] = field(default_factory=list)

    @property
    def has_content(self) -> bool:
        return bool(self.new_ipos or self.status_changes or self.nearing_listing or self.is_weekly)

    @property
    def total_events(self) -> int:
        return len(self.new_ipos) + len(self.status_changes) + len(self.nearing_listing)

    def subject_prefix(self) -> str:
        parts = []
        if self.new_ipos:
            parts.append(f"{len(self.new_ipos)} new")
        if self.status_changes:
            parts.append(f"{len(self.status_changes)} updates")
        if self.nearing_listing:
            parts.append(f"{len(self.nearing_listing)} listing soon")
        if self.is_weekly:
            return f"Weekly roundup — {len(self.weekly_all_ipos)} IPOs in pipeline"
        return ", ".join(parts) if parts else ""


def build_digest(
    new_ipos: list[dict],
    status_changes: list[dict],
    nearing_listing: list[dict],
    last_digest_time: datetime | None,
    now: datetime | None = None,
) -> Digest:
    """Decide what needs to go in today's email.

    Rules:
    - If there are new IPOs, status changes, or nearing listings → daily digest
    - If nothing happened for 7+ days → weekly roundup
    - If nothing happened and it's been <7 days → return empty digest (skip email)
    """
    if now is None:
        now = datetime.utcnow()

    digest = Digest(
        new_ipos=new_ipos,
        status_changes=status_changes,
        nearing_listing=nearing_listing,
    )

    # If there are events worth reporting, send a daily digest
    if digest.total_events > 0:
        return digest

    # Otherwise, check if it's time for a weekly roundup
    if last_digest_time is None:
        # Never sent anything — no need to send empty digest
        return Digest()

    days_since = (now - last_digest_time).days
    if days_since >= 7:
        # Time for a weekly roundup to keep you warm
        return Digest(is_weekly=True)

    # Nothing happened, and it's too soon for a weekly roundup → skip
    return Digest()
