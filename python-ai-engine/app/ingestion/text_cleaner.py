"""
app/ingestion/text_cleaner.py

Legal-preserving text cleaning:
- Normalizes unusual whitespace
- Removes clearly repeated headers/footers and standalone page numbers
- Preserves section numbers, subsection numbering, legal references, punctuation,
  and paragraph boundaries.
"""

from __future__ import annotations

import re
from typing import Iterable

_STANDALONE_PAGE_NUM_RE = re.compile(
    r"^\s*(?:page\s+\d+(?:\s+of\s+\d+)?|[-–—]?\s*\d{1,4}\s*[-–—]?)\s*$",
    re.IGNORECASE,
)
_INLINE_WHITESPACE_RE = re.compile(r"[ \t\f\v\u00a0]+")
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")


def clean_legal_text(
    text: str, repeated_headers_footers: Iterable[str] | None = None
) -> str:
    """
    Clean extracted legal text while preserving legal structure and meaning.
    """
    if not text:
        return ""

    repeated_set = {line.strip() for line in (repeated_headers_footers or []) if line.strip()}
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    cleaned_lines: list[str] = []
    for raw_line in normalized.split("\n"):
        line = _INLINE_WHITESPACE_RE.sub(" ", raw_line).strip()
        if not line:
            cleaned_lines.append("")
            continue
        if line in repeated_set:
            continue
        if _STANDALONE_PAGE_NUM_RE.match(line):
            continue
        cleaned_lines.append(line)

    joined = "\n".join(cleaned_lines)
    joined = _EXCESS_NEWLINES_RE.sub("\n\n", joined)
    return joined.strip()
