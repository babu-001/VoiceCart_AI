"""Spoken-form text normalization for accessible Text-to-Speech (English & Tamil, INR)."""
from __future__ import annotations

import re


def _format_inr(match: re.Match) -> str:
    raw_rupees = match.group(1).replace(",", "")
    raw_paise = match.group(2)
    rupees = int(raw_rupees) if raw_rupees else 0
    paise = int(raw_paise) if raw_paise else 0
    rupee_word = "rupee" if rupees == 1 else "rupees"
    if paise == 0:
        return f"{rupees} {rupee_word}"
    paise_word = "paisa" if paise == 1 else "paise"
    return f"{rupees} {rupee_word} and {paise} {paise_word}"


def _format_inr_tamil(match: re.Match) -> str:
    raw_rupees = match.group(1).replace(",", "")
    rupees = int(raw_rupees) if raw_rupees else 0
    return f"{rupees} ரூபாய்"


def normalize_for_speech(text: str, language: str = "en-IN") -> str:
    """Convert markdown, currency symbols, and abbreviations into natural spoken text."""
    t = text.strip()
    t = re.sub(r"[*_`#]+", "", t)
    if language == "ta-IN":
        t = re.sub(r"(?:₹|Rs\.?|INR)\s*([\d,]+)(?:\.(\d{1,2}))?", _format_inr_tamil, t, flags=re.I)
    else:
        t = re.sub(r"(?:₹|Rs\.?|INR)\s*([\d,]+)(?:\.(\d{1,2}))?", _format_inr, t, flags=re.I)
    t = re.sub(r"(\d)\s*%", r"\1 percent", t)
    t = t.replace("—", ", ").replace("–", ", ")
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()
