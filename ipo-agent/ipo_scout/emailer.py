from __future__ import annotations

from datetime import datetime

from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail, HtmlContent, From, To

from ipo_scout.scoring import compute_score, classify_importance
from ipo_scout.workflow import Digest


class IpoEmailer:
    """Sends IPO digest emails via SendGrid."""

    def __init__(self, api_key: str, from_email: str, to_email: str):
        self.client = SendGridAPIClient(api_key)
        self.from_email = from_email
        self.to_email = to_email

    def send(self, digest: Digest) -> str:
        """Build and send the right email template based on digest content."""
        if not digest.has_content:
            return ""

        now = datetime.now()
        date_str = now.strftime("%d %b %Y")
        subject = self._subject(digest, date_str)
        html = self._html(digest, date_str)
        text = self._text(digest, date_str)

        # Support multiple recipients (comma-separated)
        to_list = [To(e.strip()) for e in self.to_email.split(",") if e.strip()]

        message = Mail(
            from_email=From(self.from_email, "IPO Scout"),
            to_emails=to_list,
            subject=subject,
            plain_text_content=text,
            html_content=HtmlContent(html),
        )

        response = self.client.send(message)
        return response.headers.get("X-Message-Id", "unknown")

    def _subject(self, digest: Digest, date_str: str) -> str:
        return f"IPO Scout: {digest.subject_prefix()} — {date_str}"

    # ─── HTML TEMPLATES ───────────────────────────────────────────

    def _html(self, digest: Digest, date_str: str) -> str:
        if digest.is_weekly:
            body = self._html_weekly(digest)
        else:
            body = self._html_daily(digest)

        return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:700px;margin:0 auto;padding:20px;background:#f5f5f5;">
<div style="background:white;border-radius:8px;padding:24px;box-shadow:0 1px 3px rgba(0,0,0,0.1);">
{body}
</div>
<p style="text-align:center;color:#999;font-size:12px;margin-top:20px;">
  IPO Scout — automated daily monitoring | <a href="mailto:omkar@bhor.online" style="color:#666;">omkar@bhor.online</a>
</p>
</body>
</html>"""

    def _html_daily(self, digest: Digest) -> str:
        blocks = []

        # Section: New IPOs
        if digest.new_ipos:
            items = "\n".join(self._card(i, "New") for i in digest.new_ipos)
            blocks.append(f"""<h2 style="font-size:18px;color:#1a1a2e;margin:0 0 12px 0;">🆕 New IPOs ({len(digest.new_ipos)})</h2>{items}""")

        # Section: Status changes
        if digest.status_changes:
            items = "\n".join(self._card(i, "Updated") for i in digest.status_changes)
            blocks.append(f"""<h2 style="font-size:18px;color:#1a1a2e;margin:20px 0 12px 0;">🔄 Status Updates ({len(digest.status_changes)})</h2>{items}""")

        # Section: Nearing listing
        if digest.nearing_listing:
            items = "\n".join(self._card(i, "Listing") for i in digest.nearing_listing)
            blocks.append(f"""<h2 style="font-size:18px;color:#1a1a2e;margin:20px 0 12px 0;">📅 Listing This Week ({len(digest.nearing_listing)})</h2>{items}""")

        header = f'<h1 style="font-size:22px;color:#1a1a2e;margin:0 0 4px 0;">IPO Scout Daily</h1>'
        return header + "\n".join(blocks)

    def _html_weekly(self, digest: Digest) -> str:
        all_ipos = digest.weekly_all_ipos
        cards = "\n".join(
            self._card(i, classify_importance(compute_score(i)).upper())
            for i in all_ipos
        )

        return f"""<h1 style="font-size:22px;color:#1a1a2e;margin:0 0 4px 0;">IPO Scout Weekly Roundup</h1>
<p style="color:#666;font-size:14px;margin:0 0 20px 0;">{len(all_ipos)} IPOs in the pipeline</p>
{cards}"""

    def _card(self, ipo: dict, badge_label: str) -> str:
        score = compute_score(ipo)
        cls = classify_importance(score)
        badge_color = {"hot": "#dc2626", "notable": "#f59e0b", "normal": "#6b7280"}[cls]

        company = ipo.get("company_name", "Unknown")
        exchange = ipo.get("exchange", "")
        country = ipo.get("country", "")
        price_low = ipo.get("price_band_low")
        price_high = ipo.get("price_band_high")
        issue_size = ipo.get("issue_size_cr")
        status = ipo.get("status", "upcoming")
        sector = ipo.get("sector", "")
        summary = ipo.get("llm_summary", "")
        listing_date = ipo.get("listing_date", "")

        price_str = ""
        if price_low and price_high:
            price_str = f"₹{price_low:,.0f} – ₹{price_high:,.0f}"
        elif price_low:
            price_str = f"₹{price_low:,.0f}"

        issue_str = f"₹{issue_size:,.0f} Cr" if issue_size else ""
        date_str = f"Listing: {listing_date}" if listing_date else ""

        return f"""<div style="border:1px solid #e5e7eb;border-radius:6px;padding:14px;margin-bottom:10px;border-left:4px solid {badge_color};">
<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
<span style="background:{badge_color};color:white;font-size:10px;font-weight:700;padding:1px 7px;border-radius:8px;">{badge_label}</span>
<span style="font-size:11px;color:#6b7280;background:#f3f4f6;padding:1px 6px;border-radius:4px;">{score}</span>
<strong style="font-size:15px;">{company}</strong>
<span style="font-size:12px;color:#6b7280;">{exchange} · {country}</span>
</div>
<div style="font-size:12px;color:#4b5563;">
{price_str}{" · " if price_str and issue_str else ""}{issue_str}{" · " if (price_str or issue_str) and date_str else ""}{date_str}
<span style="margin-left:6px;background:#f3f4f6;padding:1px 5px;border-radius:3px;font-size:10px;text-transform:uppercase;">{status}</span>
{sector and f'<span style="margin-left:6px;">| {sector}</span>' or ''}
</div>
{summary and f'<div style="font-size:12px;line-height:1.5;color:#374151;margin-top:6px;">{summary}</div>' or ''}
{ipo.get("source_url") and f'<div style="margin-top:6px;"><a href="{ipo["source_url"]}" style="font-size:11px;color:#2563eb;">View source</a></div>' or ''}
</div>"""

    # ─── PLAIN TEXT FALLBACK ──────────────────────────────────────

    def _text(self, digest: Digest, date_str: str) -> str:
        lines = [f"IPO Scout -- {digest.subject_prefix()} -- {date_str}", ""]

        if digest.new_ipos:
            lines.append(f"NEW IPOs ({len(digest.new_ipos)}):")
            for i in digest.new_ipos:
                lines.append(f"  {i.get('company_name','')} ({i.get('exchange','')}) — {i.get('status','')}")
            lines.append("")

        if digest.status_changes:
            lines.append(f"STATUS UPDATES ({len(digest.status_changes)}):")
            for i in digest.status_changes:
                lines.append(f"  {i.get('company_name','')} → {i.get('status','')}")
            lines.append("")

        if digest.nearing_listing:
            lines.append(f"LISTING THIS WEEK ({len(digest.nearing_listing)}):")
            for i in digest.nearing_listing:
                lines.append(f"  {i.get('company_name','')} — {i.get('listing_date','')}")
            lines.append("")

        if digest.is_weekly:
            lines.append(f"WEEKLY ROUNDUP — {len(digest.weekly_all_ipos)} IPOs in pipeline")
            for i in digest.weekly_all_ipos:
                lines.append(f"  {i.get('company_name','')} [{i.get('status','')}]")
            lines.append("")

        lines.append("---")
        lines.append("IPO Scout -- automated daily monitoring | omkar@bhor.online")
        return "\n".join(lines)
