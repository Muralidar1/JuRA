"""
app/chunking/legal_chunker.py

Legal-aware chunking with deterministic SHA-256 identifiers and full provenance
preservation. Keeps complete legal units (sections + subsections) together
whenever possible, splitting only on size overflow with parent context preserved.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.parsing.legal_parser import ParsedLegalUnit, UnitType


def unit_mapping_key(unit_type: UnitType, section_or_rule: Optional[str]) -> str:
    """Build a stable lookup key from parsed legal unit type and section/rule ref."""
    ref = section_or_rule.strip() if isinstance(section_or_rule, str) and section_or_rule.strip() else "UNPARSED"
    return f"{unit_type}|{ref}"


class ProvisionUnitMapping(BaseModel):
    """Authoritative per-unit provenance mapping sourced from Java/PostgreSQL."""

    unit_type: UnitType
    section_or_rule: Optional[str] = None
    provision_id: str
    provision_version_id: str
    legal_status: Optional[str] = None
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None


class ChunkCorpusContext(BaseModel):
    """Authoritative corpus & temporal metadata attached to generated chunks."""

    instrument_id: str
    provision_id: Optional[str] = None
    provision_version_id: Optional[str] = None
    source_document_id: str
    corpus_release_id: str
    corpus_release_tag: str
    legal_status: str = "UNKNOWN"
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    unit_mappings: dict[str, ProvisionUnitMapping] = Field(default_factory=dict)
    ambiguous_mapping_keys: set[str] = Field(default_factory=set)


def load_unit_mappings_file(
    file_path: str | Path,
) -> tuple[dict[str, ProvisionUnitMapping], set[str]]:
    """
    Load explicit per-unit provenance mappings from a JSON file exported from
    authoritative PostgreSQL/Java records.

    Expected JSON format: a list of objects (or {"mappings": [...]}) with:
      - unit_type: "SECTION" | "RULE" | "SCHEDULE" | "CHAPTER" | "UNPARSED"
      - section_or_rule: e.g. "Section 34", "Rule 3", or null
      - provision_id: authoritative provision ID
      - provision_version_id: authoritative provision version ID
      - optional: legal_status, valid_from, valid_to

    Duplicate keys are flagged in ambiguous_keys rather than silently overwritten.
    """
    raw = json.loads(Path(file_path).read_text(encoding="utf-8"))
    items = raw["mappings"] if isinstance(raw, dict) and "mappings" in raw else raw
    if not isinstance(items, list):
        raise ValueError("Provision mapping JSON must be a list or an object with a 'mappings' list")

    mappings: dict[str, ProvisionUnitMapping] = {}
    ambiguous: set[str] = set()
    for entry in items:
        mapping = ProvisionUnitMapping.model_validate(entry)
        key = unit_mapping_key(mapping.unit_type, mapping.section_or_rule)
        if key in mappings or key in ambiguous:
            ambiguous.add(key)
            mappings.pop(key, None)
        else:
            mappings[key] = mapping
    return mappings, ambiguous


class LegalChunk(BaseModel):
    """A legal-aware chunk with deterministic ID and full provenance."""

    chunk_id: str
    instrument_id: str
    provision_id: Optional[str] = None
    provision_version_id: Optional[str] = None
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
    provenance_status: Literal["RESOLVED", "UNRESOLVED", "AMBIGUOUS"] = "RESOLVED"
    provenance_error: Optional[str] = None
    chunk_index: int = Field(..., ge=0)
    total_chunks_in_unit: int = Field(..., ge=1)
    text: str


def compute_deterministic_chunk_id(
    context: ChunkCorpusContext,
    unit: ParsedLegalUnit,
    chunk_index: int,
    text: str,
    provision_version_id: Optional[str] = None,
) -> str:
    """
    Generate a deterministic SHA-256 chunk ID so repeated ingestion of the
    same document and legal unit produces identical IDs without duplicates.
    """
    effective_version_id = provision_version_id or context.provision_version_id or "UNRESOLVED_VERSION"
    canonical = "|".join(
        [
            context.corpus_release_id,
            context.instrument_id,
            effective_version_id,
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


def _resolve_unit_provenance(
    unit: ParsedLegalUnit,
    context: ChunkCorpusContext,
    is_multi_provision: bool,
) -> tuple[
    Optional[str],
    Optional[str],
    str,
    Optional[date],
    Optional[date],
    Literal["RESOLVED", "UNRESOLVED", "AMBIGUOUS"],
    Optional[str],
]:
    """
    Resolve authoritative provision_id and provision_version_id for a parsed unit.
    Never silently falls back to a single global provision_id for multi-provision PDFs.
    """
    key = unit_mapping_key(unit.unit_type, unit.section_or_rule)

    if key in context.ambiguous_mapping_keys:
        return (
            None,
            None,
            context.legal_status,
            context.valid_from,
            context.valid_to,
            "AMBIGUOUS",
            f"Ambiguous provision mapping for '{key}'",
        )

    if key in context.unit_mappings:
        mapping = context.unit_mappings[key]
        return (
            mapping.provision_id,
            mapping.provision_version_id,
            mapping.legal_status or context.legal_status,
            mapping.valid_from if mapping.valid_from is not None else context.valid_from,
            mapping.valid_to if mapping.valid_to is not None else context.valid_to,
            "RESOLVED",
            None,
        )

    if context.unit_mappings or is_multi_provision:
        return (
            None,
            None,
            context.legal_status,
            context.valid_from,
            context.valid_to,
            "UNRESOLVED",
            f"No authoritative provision mapping found for '{key}'",
        )

    if unit.unit_type == "UNPARSED" or not unit.parsed_confidently:
        return (
            None,
            None,
            context.legal_status,
            context.valid_from,
            context.valid_to,
            "UNRESOLVED",
            f"UNPARSED unit '{key}' cannot inherit document-level provision_id without an explicit mapping",
        )

    if not context.provision_id or not context.provision_version_id:
        return (
            context.provision_id,
            context.provision_version_id,
            context.legal_status,
            context.valid_from,
            context.valid_to,
            "UNRESOLVED",
            f"Missing provision_id or provision_version_id for '{key}'",
        )

    return (
        context.provision_id,
        context.provision_version_id,
        context.legal_status,
        context.valid_from,
        context.valid_to,
        "RESOLVED",
        None,
    )


def chunk_legal_units(
    units: list[ParsedLegalUnit],
    context: ChunkCorpusContext,
    max_chunk_chars: int = 1500,
    overlap_chars: int = 150,
) -> list[LegalChunk]:
    """
    Convert parsed legal units into deterministic, legal-aware chunks.
    """
    distinct_identified_units = {
        unit_mapping_key(u.unit_type, u.section_or_rule)
        for u in units
        if u.parsed_confidently and u.section_or_rule
    }
    is_multi_provision = len(distinct_identified_units) > 1

    raw_chunks: list[LegalChunk] = []

    for unit in units:
        (
            prov_id,
            prov_ver_id,
            legal_status,
            valid_from,
            valid_to,
            prov_status,
            prov_error,
        ) = _resolve_unit_provenance(unit, context, is_multi_provision)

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
            chunk_id = compute_deterministic_chunk_id(
                context,
                unit,
                idx,
                part_text,
                provision_version_id=prov_ver_id,
            )
            raw_chunks.append(
                LegalChunk(
                    chunk_id=chunk_id,
                    instrument_id=context.instrument_id,
                    provision_id=prov_id,
                    provision_version_id=prov_ver_id,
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
                    legal_status=legal_status,
                    valid_from=valid_from,
                    valid_to=valid_to,
                    parsed_confidently=unit.parsed_confidently,
                    provenance_status=prov_status,
                    provenance_error=prov_error,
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
