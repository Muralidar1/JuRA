"""
app/parsing/legal_parser.py

Deterministic parser for Indian statutory and regulatory structures:
Chapter, Section, Subsection, Clause, Sub-clause, Rule, Schedule.
Unrecognized blocks are marked as UNPARSED rather than inventing identifiers.
"""

from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

UnitType = Literal["CHAPTER", "SECTION", "RULE", "SCHEDULE", "UNPARSED"]

_CHAPTER_RE = re.compile(r"^\s*CHAPTER\s+([IVXLCDM]+|\d+)\b(?:\s*[-–—:]\s*(.*))?$", re.IGNORECASE)
_SCHEDULE_RE = re.compile(
    r"^\s*(?:THE\s+)?(?:(FIRST|SECOND|THIRD|FOURTH|FIFTH|\d+(?:ST|ND|RD|TH)?)\s+SCHEDULE|SCHEDULE\s*([IVXLCDM]+|\d+)?)\b(.*)$",
    re.IGNORECASE,
)
_EXPLICIT_RULE_RE = re.compile(r"^\s*Rule\s+(\d+[A-Z]?)\s*[.\-–—:]\s*(.*)$", re.IGNORECASE)
_EXPLICIT_SECTION_RE = re.compile(r"^\s*Section\s+(\d+[A-Z]?)\s*[.\-–—:]\s*(.*)$", re.IGNORECASE)
_NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+[A-Z]?)\.\s+(.*)$")
_SUBSECTION_RE = re.compile(r"^\s*(\(\d+[A-Z]?\)|\(\s*[a-z]\s*\)|\([ivxlcdm]+\))\s+", re.IGNORECASE)


class CleanedPage(BaseModel):
    """Cleaned text associated with its source page number."""

    page_number: int = Field(..., ge=1)
    text: str


class ParsedLegalUnit(BaseModel):
    """A parsed structural unit from a legal document."""

    unit_type: UnitType
    chapter: Optional[str] = None
    section_or_rule: Optional[str] = None
    heading: Optional[str] = None
    subsections: list[str] = Field(default_factory=list)
    text: str
    page_start: int = Field(..., ge=1)
    page_end: int = Field(..., ge=1)
    parsed_confidently: bool = True


def _extract_heading_from_body(rest: str) -> Optional[str]:
    """Extract short heading before em-dash/en-dash if present (Indian statute convention)."""
    for sep in ("—", "–", ".—", ".-"):
        if sep in rest:
            candidate = rest.split(sep, 1)[0].strip(" .")
            if 0 < len(candidate) <= 180:
                return candidate
    return None


def _detect_subsections(text: str) -> list[str]:
    """Collect unique subsection/clause/sub-clause markers in order of appearance."""
    found: list[str] = []
    for line in text.splitlines():
        match = _SUBSECTION_RE.match(line)
        if match:
            marker = re.sub(r"\s+", "", match.group(1))
            if marker not in found:
                found.append(marker)
    return found


def parse_legal_pages(
    pages: list[CleanedPage], default_numbered_unit: Literal["SECTION", "RULE"] = "SECTION"
) -> list[ParsedLegalUnit]:
    """
    Parse cleaned pages into deterministic legal structural units.
    Subsections and clauses remain attached to their parent Section or Rule.
    """
    units: list[ParsedLegalUnit] = []
    current_chapter: Optional[str] = None
    current_unit: Optional[dict] = None

    def flush_current() -> None:
        nonlocal current_unit
        if current_unit is None:
            return
        full_text = "\n".join(current_unit["lines"]).strip()
        if full_text:
            units.append(
                ParsedLegalUnit(
                    unit_type=current_unit["unit_type"],
                    chapter=current_unit["chapter"],
                    section_or_rule=current_unit["section_or_rule"],
                    heading=current_unit["heading"],
                    subsections=_detect_subsections(full_text),
                    text=full_text,
                    page_start=current_unit["page_start"],
                    page_end=current_unit["page_end"],
                    parsed_confidently=current_unit["parsed_confidently"],
                )
            )
        current_unit = None

    for page in pages:
        if not page.text.strip():
            continue
        for raw_line in page.text.splitlines():
            line = raw_line.strip()
            if not line:
                if current_unit is not None:
                    current_unit["lines"].append("")
                continue

            chap_match = _CHAPTER_RE.match(line)
            if chap_match:
                flush_current()
                chap_id = chap_match.group(1).upper()
                chap_title = (chap_match.group(2) or "").strip()
                current_chapter = f"Chapter {chap_id}" + (f" - {chap_title}" if chap_title else "")
                continue

            sched_match = _SCHEDULE_RE.match(line)
            if sched_match:
                flush_current()
                sched_num = (sched_match.group(1) or sched_match.group(2) or "").strip()
                sched_label = f"Schedule {sched_num}".strip() if sched_num else "Schedule"
                current_unit = {
                    "unit_type": "SCHEDULE",
                    "chapter": current_chapter,
                    "section_or_rule": sched_label,
                    "heading": (sched_match.group(3) or "").strip() or None,
                    "lines": [line],
                    "page_start": page.page_number,
                    "page_end": page.page_number,
                    "parsed_confidently": True,
                }
                continue

            rule_match = _EXPLICIT_RULE_RE.match(line)
            sec_match = _EXPLICIT_SECTION_RE.match(line)
            num_match = _NUMBERED_HEADING_RE.match(line)

            if rule_match or sec_match or num_match:
                flush_current()
                if rule_match:
                    unit_type: UnitType = "RULE"
                    label = f"Rule {rule_match.group(1)}"
                    rest = rule_match.group(2)
                elif sec_match:
                    unit_type = "SECTION"
                    label = f"Section {sec_match.group(1)}"
                    rest = sec_match.group(2)
                else:
                    assert num_match is not None
                    unit_type = default_numbered_unit
                    prefix = "Rule" if default_numbered_unit == "RULE" else "Section"
                    label = f"{prefix} {num_match.group(1)}"
                    rest = num_match.group(2)

                current_unit = {
                    "unit_type": unit_type,
                    "chapter": current_chapter,
                    "section_or_rule": label,
                    "heading": _extract_heading_from_body(rest),
                    "lines": [line],
                    "page_start": page.page_number,
                    "page_end": page.page_number,
                    "parsed_confidently": True,
                }
                continue

            if current_unit is None:
                current_unit = {
                    "unit_type": "UNPARSED",
                    "chapter": current_chapter,
                    "section_or_rule": None,
                    "heading": None,
                    "lines": [line],
                    "page_start": page.page_number,
                    "page_end": page.page_number,
                    "parsed_confidently": False,
                }
            else:
                current_unit["lines"].append(line)
                current_unit["page_end"] = page.page_number

    flush_current()
    return units
