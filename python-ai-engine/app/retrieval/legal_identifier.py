"""
app/retrieval/legal_identifier.py

Phase 8: Exact legal identifier recognition and normalization.
Recognizes references like:
  - Section 2, Sec. 2, s. 2, Section 2(1), Section 2(1)(a)
  - Rule 5, Rule 5(2)
  - Schedule I, Schedule 1, First Schedule
Never treats arbitrary numbers in natural language (e.g., "50 lakh", "2020") as identifiers,
and never confuses Section 2 with Section 20 or Rule 5 with Rule 15.
"""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field


_ROMAN_TO_INT = {
    "I": "1",
    "II": "2",
    "III": "3",
    "IV": "4",
    "V": "5",
    "VI": "6",
    "VII": "7",
    "VIII": "8",
    "IX": "9",
    "X": "10",
}

_ORDINAL_TO_INT = {
    "FIRST": "1",
    "SECOND": "2",
    "THIRD": "3",
    "FOURTH": "4",
    "FIFTH": "5",
}

_SECTION_RE = re.compile(
    r"\b(?:sections?|secs?\.?|s\.?)\s+(\d+[A-Za-z]?(?:\([A-Za-z0-9]+\))*)",
    re.IGNORECASE,
)
_RULE_RE = re.compile(
    r"\b(?:rules?|r\.?)\s+(\d+[A-Za-z]?(?:\([A-Za-z0-9]+\))*)",
    re.IGNORECASE,
)
_ARTICLE_RE = re.compile(
    r"\b(?:articles?|arts?\.?)\s+(\d+[A-Za-z]?(?:\([A-Za-z0-9]+\))*)",
    re.IGNORECASE,
)
_SCHEDULE_RE = re.compile(
    r"\b(?:(first|second|third|fourth|fifth)\s+schedule|schedule\s+(?:no\.?\s*)?([IVX]+|\d+))\b",
    re.IGNORECASE,
)


class NormalizedLegalIdentifier(BaseModel):
    kind: str  # "SECTION" | "RULE" | "SCHEDULE"
    number: str  # e.g. "2", "2(1)", "2(1)(a)", "5(2)", "1"
    canonical: str  # e.g. "SECTION:2(1)(a)"
    raw_text: str


class IdentifierMatchSignal(BaseModel):
    matched: bool = False
    matched_identifier: Optional[str] = None
    matched_fields: list[str] = Field(default_factory=list)


def normalize_identifier_number(raw: str) -> str:
    """Normalize harmless whitespace/casing in an identifier number without altering meaning."""
    cleaned = re.sub(r"\s+", "", raw.strip())
    return cleaned.lower()


def extract_legal_identifiers(query: str) -> list[NormalizedLegalIdentifier]:
    """Extract and normalize explicit Section, Rule, and Schedule identifiers from a query."""
    if not query or not query.strip():
        return []

    found: list[NormalizedLegalIdentifier] = []
    seen: set[str] = set()

    for match in _SECTION_RE.finditer(query):
        num = normalize_identifier_number(match.group(1))
        canonical = f"SECTION:{num}"
        if canonical not in seen:
            seen.add(canonical)
            found.append(
                NormalizedLegalIdentifier(
                    kind="SECTION",
                    number=num,
                    canonical=canonical,
                    raw_text=match.group(0).strip(),
                )
            )

    for match in _RULE_RE.finditer(query):
        num = normalize_identifier_number(match.group(1))
        canonical = f"RULE:{num}"
        if canonical not in seen:
            seen.add(canonical)
            found.append(
                NormalizedLegalIdentifier(
                    kind="RULE",
                    number=num,
                    canonical=canonical,
                    raw_text=match.group(0).strip(),
                )
            )

    for match in _ARTICLE_RE.finditer(query):
        num = normalize_identifier_number(match.group(1))
        canonical = f"ARTICLE:{num}"
        if canonical not in seen:
            seen.add(canonical)
            found.append(
                NormalizedLegalIdentifier(
                    kind="ARTICLE",
                    number=num,
                    canonical=canonical,
                    raw_text=match.group(0).strip(),
                )
            )

    for match in _SCHEDULE_RE.finditer(query):
        ord_word = match.group(1)
        sched_num = match.group(2)
        if ord_word:
            num = _ORDINAL_TO_INT.get(ord_word.upper(), ord_word.lower())
        else:
            upper_num = sched_num.upper()
            num = _ROMAN_TO_INT.get(upper_num, normalize_identifier_number(sched_num))
        canonical = f"SCHEDULE:{num}"
        if canonical not in seen:
            seen.add(canonical)
            found.append(
                NormalizedLegalIdentifier(
                    kind="SCHEDULE",
                    number=num,
                    canonical=canonical,
                    raw_text=match.group(0).strip(),
                )
            )

    return found


def strip_legal_identifiers(query: str) -> tuple[list[NormalizedLegalIdentifier], str]:
    """
    Extract recognized legal identifiers and return (identifiers, remaining_fts_query).
    Strips only matched identifier spans so unit words like 'Section', 'Rule', 'Article'
    do not cause PostgreSQL websearch_to_tsquery to reject valid queries, while preserving
    meaningful non-identifier numbers and descriptive terms.
    """
    identifiers = extract_legal_identifiers(query)
    if not query or not query.strip():
        return identifiers, ""
    stripped = query
    for pattern in (_SECTION_RE, _RULE_RE, _ARTICLE_RE, _SCHEDULE_RE):
        stripped = pattern.sub(" ", stripped)
    remaining = re.sub(r"\s+", " ", stripped).strip()
    return identifiers, remaining


def match_chunk_identifiers(
    identifiers: list[NormalizedLegalIdentifier],
    section_number: Optional[str],
    heading: Optional[str] = None,
    unit_type: Optional[str] = None,
) -> IdentifierMatchSignal:
    """
    Check whether a chunk's metadata matches any extracted legal identifier.
    Strictly avoids prefix confusion (e.g. Section 2 never matches Section 20).
    """
    if not identifiers:
        return IdentifierMatchSignal()

    norm_sec = normalize_identifier_number(section_number) if section_number else None
    norm_unit = unit_type.strip().upper() if unit_type else None
    sec_base = norm_sec.split("(", 1)[0] if norm_sec else None

    for ident in identifiers:
        ident_base = ident.number.split("(", 1)[0]
        matched_fields: list[str] = []

        if norm_sec:
            # Exact match on full section/subsection (e.g., "2(1)(a)" == "2(1)(a)" or "2" == "2")
            # Also match base section if chunk's section_number is the parent section "2" and query asks "2(1)"
            kind_compatible = norm_unit is None or norm_unit == ident.kind or (
                ident.kind == "SECTION" and norm_unit in {"SECTION", "SUBSECTION", "CLAUSE"}
            )
            if kind_compatible and (norm_sec == ident.number or ( "(" in ident.number and norm_sec == ident_base )):
                matched_fields.append("section_number")

        if heading and not matched_fields:
            # Exact word-boundary match in heading (e.g., "Section 2" not followed by another digit)
            pattern = re.compile(
                rf"\b{re.escape(ident.kind.lower())}\s+{re.escape(ident.number)}(?![0-9a-zA-Z(])",
                re.IGNORECASE,
            )
            if pattern.search(heading):
                matched_fields.append("heading")

        if matched_fields:
            return IdentifierMatchSignal(
                matched=True,
                matched_identifier=ident.canonical,
                matched_fields=matched_fields,
            )

    return IdentifierMatchSignal()
