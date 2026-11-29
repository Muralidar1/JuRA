"""
app/chunking/legal_chunker.py

Legal-aware chunking with deterministic SHA-256 identifiers and full provenance
preservation. Keeps complete legal units (sections + subsections) together
whenever possible, splitting only on size overflow with parent context preserved.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

from app.parsing.legal_parser import ParsedLegalUnit, UnitType


class ChunkCorpusContext(BaseModel):
    """Authoritative corpus & temporal metadata attached to generated chunks."""

    instrument_id: str
    provision_id: str
    provision_version_id: str
    source_document_id: str
    corpus_release_id: str
    corpus_release_tag: str
    legal_status: str = "UNKNOWN"
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None


class LegalChunk(BaseModel):
    """A legal-aware chunk with deterministic ID and full provenance."""

    chunk_id: str
    instrument_id: str
    provision_id: str
    provision_version_id: str
    source_document_id: str
    corpus_release_id: str
    corpus_release_tag: str
    unit_type: UnitType
    chapter: Optional[str] = None
    section_or_rule: Optional[str] = None
    heading: Optional[str] = None
    subsections: list[str] = Field(default_factory=list)
    page_start: int = Field(..., ge=1)
    page_end: int = Field(..., ge=1)
    legal_status: str
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    parsed_confidently: bool = True
    chunk_index: int = Field(..., ge=0)
    total_chunks_in_unit: int = Field(..., ge=1)
    text: str


def compute_deterministic_chunk_id(
    context: ChunkCorpusContext,
    unit: ParsedLegalUnit,
    chunk_index: int,
    text: str,
) -> str:
    """
    Generate a deterministic SHA-256 chunk ID so repeated ingestion of the
    same document and legal unit produces identical IDs without duplicates.
    """
    canonical = "|".join(
        [
            context.corpus_release_id,
            context.instrument_id,
            context.provision_version_id,
            context.source_document_id,
            unit.unit_type,
            unit.section_or_rule or "UNPARSED",
            str(chunk_index),
            text.strip(),
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _split_preserving_paragraphs(
    text: str, max_chars: int, overlap_chars: int, parent_prefix: str
) -> list[str]:
    """Split oversized legal text along paragraph/line boundaries with controlled overlap."""
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    pieces: list[str] = []
    current = ""

    for para in paragraphs:
        candidate = f"{current}\n{para}".strip() if current else para
        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            pieces.append(current)
            tail = current[-overlap_chars:].strip() if overlap_chars > 0 else ""
            prefix = f"{parent_prefix}\n" if parent_prefix and not para.startswith(parent_prefix) else ""
            current = f"{prefix}{tail}\n{para}".strip() if tail else f"{prefix}{para}".strip()
        else:
            # Single paragraph exceeds max_chars; split cleanly by character window
            start = 0
            while start < len(para):
                end = min(start + max_chars, len(para))
                slice_text = para[start:end].strip()
                if start > 0 and parent_prefix:
                    slice_text = f"{parent_prefix}\n{slice_text}"
                pieces.append(slice_text)
                if end >= len(para):
                    break
                start = max(start + 1, end - overlap_chars)
            current = ""

    if current:
        pieces.append(current)
    return pieces


def chunk_legal_units(
    units: list[ParsedLegalUnit],
    context: ChunkCorpusContext,
    max_chunk_chars: int = 1500,
    overlap_chars: int = 150,
) -> list[LegalChunk]:
    """
    Convert parsed legal units into deterministic, legal-aware chunks.
    """
    raw_chunks: list[LegalChunk] = []

    for unit in units:
        parent_prefix = unit.section_or_rule or ""
        if len(unit.text) <= max_chunk_chars:
            text_parts = [unit.text]
        else:
            text_parts = _split_preserving_paragraphs(
                unit.text,
                max_chars=max_chunk_chars,
                overlap_chars=overlap_chars,
                parent_prefix=parent_prefix,
            )

        total_parts = len(text_parts)
        for idx, part_text in enumerate(text_parts):
            chunk_id = compute_deterministic_chunk_id(context, unit, idx, part_text)
            raw_chunks.append(
                LegalChunk(
                    chunk_id=chunk_id,
                    instrument_id=context.instrument_id,
                    provision_id=context.provision_id,
                    provision_version_id=context.provision_version_id,
                    source_document_id=context.source_document_id,
                    corpus_release_id=context.corpus_release_id,
                    corpus_release_tag=context.corpus_release_tag,
                    unit_type=unit.unit_type,
                    chapter=unit.chapter,
                    section_or_rule=unit.section_or_rule,
                    heading=unit.heading,
                    subsections=unit.subsections,
                    page_start=unit.page_start,
                    page_end=unit.page_end,
                    legal_status=context.legal_status,
                    valid_from=context.valid_from,
                    valid_to=context.valid_to,
                    parsed_confidently=unit.parsed_confidently,
                    chunk_index=idx,
                    total_chunks_in_unit=total_parts,
                    text=part_text,
                )
            )

    return deduplicate_chunks(raw_chunks)


def deduplicate_chunks(chunks: list[LegalChunk]) -> list[LegalChunk]:
    """Deduplicate chunks by deterministic chunk_id while preserving order."""
    seen: set[str] = set()
    unique: list[LegalChunk] = []
    for chunk in chunks:
        if chunk.chunk_id not in seen:
            seen.add(chunk.chunk_id)
            unique.append(chunk)
    return unique
