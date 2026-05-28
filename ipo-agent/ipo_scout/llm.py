from __future__ import annotations

import json
import re

from google import genai
from google.genai import types


SYSTEM_PROMPT = """You are an IPO analyst. Given a regulatory filing (DRHP, RHP, S-1, or F-1), produce a concise 3-paragraph summary:

PARAGRAPH 1 (Business Overview): What the company does, its revenue model, key markets, and competitive position. 3-4 sentences.

PARAGRAPH 2 (Key Risks + Red Flags): The most material risks from the filing — regulatory, financial, competitive, governance. Be specific. 2-3 sentences.

PARAGRAPH 3 (Terms + Why It Matters): Price band, issue size, lot size, use of proceeds, listing exchange. Why an Indian retail investor should or should not care. 2-3 sentences.

Also return a JSON object with:
- risk_score: integer 1-10 (1=lowest risk, 10=highest risk)
- interest_score: integer 1-10 (1=lowest traction, 10=highest interest for Indian investors)
- sector: string (one word, e.g. "fintech", "manufacturing", "pharma")

Return format: First the 3 paragraphs separated by blank lines, then the JSON on the last line.
"""


def extract_key_sections(filing_text: str) -> str:
    """Extract the most relevant sections from a filing to fit context windows."""
    markers = [
        ("PROSPECTUS SUMMARY", "RISK FACTORS"),
        ("RISK FACTORS", "USE OF PROCEEDS"),
        ("USE OF PROCEEDS", "MANAGEMENT"),
    ]
    sections = []
    upper = filing_text.upper()

    for start_marker, end_marker in markers:
        start_idx = upper.find(start_marker)
        if start_idx == -1:
            continue
        end_idx = upper.find(end_marker, start_idx + len(start_marker))
        if end_idx == -1:
            end_idx = start_idx + 4000
        excerpt = filing_text[start_idx:end_idx][:4000]
        sections.append(excerpt)

    if sections:
        return "\n---\n".join(sections)
    return filing_text[:8000]


class IpoSummarizer:
    """Summarizes IPO filing documents using Google Gemini."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash-lite"):
        self.client = genai.Client(api_key=api_key)
        self.model = model

    def summarize(self, filing_text: str, company_name: str) -> dict:
        """Run a filing through Gemini. Returns summary, risk_score, interest_score, sector."""
        truncated = extract_key_sections(filing_text)
        contents = (
            f"Filing for: {company_name}\n\n{truncated}\n\n"
            'Then end with ONLY a JSON object on its own line (no markdown, no backticks):\n'
            '{"risk_score": 5, "interest_score": 5, "sector": "tech"}'
        )

        response = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                max_output_tokens=4096,
            ),
        )
        return self._parse_response(response.text)

    def _parse_response(self, text: str) -> dict:
        # Remove markdown code fences so JSON is exposed
        clean = re.sub(r"```(?:json)?\s*\n?", "", text).strip()

        data = {}
        end = clean.rfind("}")
        if end >= 0:
            start = clean.rfind("{", 0, end)
            if start >= 0:
                candidate = clean[start:end + 1]
                try:
                    data = json.loads(candidate)
                    summary = clean[:start].strip()
                except json.JSONDecodeError:
                    summary = clean
            else:
                summary = clean
        else:
            summary = clean

        return {
            "summary": summary,
            "risk_score": data.get("risk_score", 5),
            "interest_score": data.get("interest_score", 5),
            "sector": data.get("sector", "other"),
        }
