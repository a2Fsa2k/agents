from __future__ import annotations


def compute_score(ipo: dict, size_buckets_cr: list[float] | None = None) -> int:
    """Compute a composite score for ranking IPOs.

    Higher is better. Used for email priority ordering.
    """
    if size_buckets_cr is None:
        size_buckets_cr = [500.0, 2000.0, 5000.0]

    score = 0

    # Size bonus: bigger issues signal more institutional interest
    issue_size = ipo.get("issue_size_cr") or 0
    if issue_size >= (size_buckets_cr[2] if len(size_buckets_cr) > 2 else 5000):
        score += 5
    elif issue_size >= (size_buckets_cr[1] if len(size_buckets_cr) > 1 else 2000):
        score += 3
    elif issue_size >= (size_buckets_cr[0] if len(size_buckets_cr) > 0 else 500):
        score += 1

    # Sector bonus (from LLM enrichment or raw data)
    sector = (ipo.get("sector") or "").lower()
    high_interest_sectors = {"fintech", "technology", "it", "software", "internet",
                              "ai", "defence", "defense", "renewable", "green energy"}
    mid_interest_sectors = {"pharma", "healthcare", "consumer", "fmcg", "banking",
                             "insurance", "logistics"}
    if sector in high_interest_sectors:
        score += 3
    elif sector in mid_interest_sectors:
        score += 1

    # Market bonus: India mainboard > US > SME/global
    country = (ipo.get("country") or "").upper()
    exchange = (ipo.get("exchange") or "").upper()
    if country == "IN" and "SME" not in exchange:
        score += 2
    elif country == "US":
        score += 1

    # LLM interest score (if available, 1-10)
    interest = ipo.get("llm_interest_score")
    if interest is not None:
        score += interest

    # LLM risk penalty (if available, 1-10)
    risk = ipo.get("llm_risk_score")
    if risk is not None:
        score -= risk

    return max(score, 0)


def classify_importance(score: int) -> str:
    """Return a label for the importance level."""
    if score >= 12:
        return "hot"
    if score >= 7:
        return "notable"
    return "normal"


def size_class(issue_size_cr: float | None) -> str:
    """Return a human-readable size class."""
    if issue_size_cr is None:
        return "unknown"
    if issue_size_cr >= 10000:
        return "mega"
    if issue_size_cr >= 2000:
        return "large"
    if issue_size_cr >= 500:
        return "mid"
    return "small"
