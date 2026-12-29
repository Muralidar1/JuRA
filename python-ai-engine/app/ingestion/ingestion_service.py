"""
app/ingestion/ingestion_service.py

End-to-end Phase 3 ingestion pipeline:
PDF -> Extracted pages -> Cleaned text -> Parsed legal units -> Legal chunks -> Inspection report.
Does NOT generate embeddings or store vectors.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.chunking.legal_chunker import (
    ChunkCorpusContext,
    LegalChunk,
    chunk_legal_units,
    deduplicate_chunks,
)
from app.ingestion.pdf_loader import PdfExtractionResult, extract_pdf_pages
from app.ingestion.text_cleaner import clean_legal_text
from app.parsing.legal_parser import CleanedPage, ParsedLegalUnit, parse_legal_pages


class IngestionInspectionReport(BaseModel):
    """Structured inspection report produced by the Phase 3 ingestion pipeline."""

    document_id: str
    file_path: str
    extraction_status: Literal["SUCCESS", "PARTIAL", "FAILED"]
    total_pages: int
    empty_pages: list[int] = Field(default_factory=list)
    failed_pages: list[int] = Field(default_factory=list)
    repeated_headers_footers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    parsed_units_count: int = 0
    unparsed_units_count: int = 0
    chunks_count: int = 0
    chunks: list[LegalChunk] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def run_ingestion_pipeline(
    file_path: str | Path,
    context: ChunkCorpusContext,
    default_numbered_unit: Literal["SECTION", "RULE"] = "SECTION",
    max_chunk_chars: int = 1500,
    overlap_chars: int = 150,
) -> IngestionInspectionReport:
    """
    Execute PDF -> Extracted pages -> Cleaned text -> Parsed legal units -> Legal chunks.
    """
    extraction: PdfExtractionResult = extract_pdf_pages(
        file_path=file_path, document_id=context.source_document_id
    )

    empty_pages = [p.page_number for p in extraction.pages if p.extraction_status == "EMPTY"]
    failed_pages = [p.page_number for p in extraction.pages if p.extraction_status == "FAILED"]
    all_warnings = list(extraction.warnings)
    for page in extraction.pages:
        for warning in page.extraction_warnings:
            all_warnings.append(f"Page {page.page_number}: {warning}")

    if extraction.status == "FAILED" and not any(
        p.extraction_status == "SUCCESS" for p in extraction.pages
    ):
        return IngestionInspectionReport(
            document_id=context.source_document_id,
            file_path=extraction.file_path,
            extraction_status="FAILED",
            total_pages=extraction.total_pages,
            empty_pages=empty_pages,
            failed_pages=failed_pages,
            repeated_headers_footers=extraction.repeated_headers_footers,
            warnings=all_warnings,
        )

    cleaned_pages: list[CleanedPage] = []
    for page in extraction.pages:
        if page.extraction_status != "SUCCESS":
            continue
        cleaned = clean_legal_text(
            page.extracted_text,
            repeated_headers_footers=extraction.repeated_headers_footers,
        )
        if cleaned:
            cleaned_pages.append(CleanedPage(page_number=page.page_number, text=cleaned))

    parsed_units: list[ParsedLegalUnit] = parse_legal_pages(
        cleaned_pages, default_numbered_unit=default_numbered_unit
    )

    chunks = chunk_legal_units(
        units=parsed_units,
        context=context,
        max_chunk_chars=max_chunk_chars,
        overlap_chars=overlap_chars,
    )
    chunks = deduplicate_chunks(chunks)

    unparsed_count = sum(1 for u in parsed_units if not u.parsed_confidently)
    return IngestionInspectionReport(
        document_id=context.source_document_id,
        file_path=extraction.file_path,
        extraction_status=extraction.status,
        total_pages=extraction.total_pages,
        empty_pages=empty_pages,
        failed_pages=failed_pages,
        repeated_headers_footers=extraction.repeated_headers_footers,
        warnings=all_warnings,
        parsed_units_count=len(parsed_units),
        unparsed_units_count=unparsed_count,
        chunks_count=len(chunks),
        chunks=chunks,
    )
