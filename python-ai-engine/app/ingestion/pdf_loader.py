"""
app/ingestion/pdf_loader.py

PyMuPDF-based PDF text extraction preserving page provenance, extraction status,
and warnings without silently discarding text. No OCR in Phase 3.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Literal, Optional

import fitz  # PyMuPDF
from pydantic import BaseModel, Field


class ExtractedPage(BaseModel):
    """Extracted text and provenance for a single PDF page."""

    document_id: str
    page_number: int = Field(..., ge=1)
    extracted_text: str
    extraction_status: Literal["SUCCESS", "EMPTY", "FAILED"]
    extraction_warnings: list[str] = Field(default_factory=list)


class PdfExtractionResult(BaseModel):
    """Complete extraction output for a PDF document."""

    document_id: str
    file_path: str
    total_pages: int = Field(..., ge=0)
    status: Literal["SUCCESS", "PARTIAL", "FAILED"]
    warnings: list[str] = Field(default_factory=list)
    repeated_headers_footers: list[str] = Field(default_factory=list)
    pages: list[ExtractedPage] = Field(default_factory=list)


def detect_repeated_headers_footers(
    page_texts: list[str], min_pages: int = 3, threshold_ratio: float = 0.6
) -> list[str]:
    """
    Identify candidate header/footer lines that repeat across most pages.
    Returns exact stripped lines appearing as first or last non-empty lines.
    """
    if len(page_texts) < min_pages:
        return []

    first_lines: Counter[str] = Counter()
    last_lines: Counter[str] = Counter()

    for text in page_texts:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            continue
        first_lines[lines[0]] += 1
        if len(lines) > 1:
            last_lines[lines[-1]] += 1

    min_count = max(min_pages, int(len(page_texts) * threshold_ratio))
    repeated: list[str] = []
    for line, count in first_lines.items():
        if count >= min_count and len(line) <= 120:
            repeated.append(line)
    for line, count in last_lines.items():
        if count >= min_count and len(line) <= 120 and line not in repeated:
            repeated.append(line)
    return repeated


def extract_pdf_pages(file_path: str | Path, document_id: str) -> PdfExtractionResult:
    """
    Extract text page-by-page from a PDF using PyMuPDF.

    Handles missing files, broken PDFs, empty pages, and per-page extraction
    errors without silently discarding text.
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return PdfExtractionResult(
            document_id=document_id,
            file_path=str(path),
            total_pages=0,
            status="FAILED",
            warnings=[f"PDF file not found: {path}"],
            pages=[],
        )

    try:
        doc = fitz.open(path)
    except Exception as exc:
        return PdfExtractionResult(
            document_id=document_id,
            file_path=str(path),
            total_pages=0,
            status="FAILED",
            warnings=[f"Failed to open PDF '{path.name}': {exc}"],
            pages=[],
        )

    pages: list[ExtractedPage] = []
    doc_warnings: list[str] = []
    non_empty_texts: list[str] = []
    failed_count = 0

    try:
        total_pages = len(doc)
        if total_pages == 0:
            doc_warnings.append("PDF contains 0 pages")

        for idx in range(total_pages):
            page_num = idx + 1
            page_warnings: list[str] = []
            try:
                page = doc.load_page(idx)
                raw_text = page.get_text("text") or ""
                if not raw_text.strip():
                    page_warnings.append(
                        "Empty page: no extractable text (OCR not enabled in Phase 3)"
                    )
                    pages.append(
                        ExtractedPage(
                            document_id=document_id,
                            page_number=page_num,
                            extracted_text=raw_text,
                            extraction_status="EMPTY",
                            extraction_warnings=page_warnings,
                        )
                    )
                else:
                    non_empty_texts.append(raw_text)
                    pages.append(
                        ExtractedPage(
                            document_id=document_id,
                            page_number=page_num,
                            extracted_text=raw_text,
                            extraction_status="SUCCESS",
                            extraction_warnings=page_warnings,
                        )
                    )
            except Exception as exc:
                failed_count += 1
                page_warnings.append(f"Page extraction failed: {exc}")
                pages.append(
                    ExtractedPage(
                        document_id=document_id,
                        page_number=page_num,
                        extracted_text="",
                        extraction_status="FAILED",
                        extraction_warnings=page_warnings,
                    )
                )
    finally:
        doc.close()

    repeated = detect_repeated_headers_footers(non_empty_texts)
    if total_pages == 0:
        overall_status: Literal["SUCCESS", "PARTIAL", "FAILED"] = "FAILED"
    elif failed_count == total_pages:
        overall_status = "FAILED"
    elif failed_count > 0 or any(p.extraction_status == "EMPTY" for p in pages):
        overall_status = "PARTIAL"
    else:
        overall_status = "SUCCESS"

    return PdfExtractionResult(
        document_id=document_id,
        file_path=str(path),
        total_pages=total_pages,
        status=overall_status,
        warnings=doc_warnings,
        repeated_headers_footers=repeated,
        pages=pages,
    )
