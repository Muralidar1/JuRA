"""
tests/test_ingestion_pipeline.py

Phase 3 tests for:
- PDF extraction (PyMuPDF, empty pages, broken PDFs, repeated headers/footers)
- Legal text cleaning (preserving section/subsection numbering & references)
- Legal parsing (Chapter, Section, Subsection, Rule, Schedule, UNPARSED fallback)
- Legal-aware chunking & metadata preservation
- Deterministic stable chunk IDs & duplicate ingestion deduplication
- CLI inspection script
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import fitz
import pytest

from app.chunking.legal_chunker import (
    ChunkCorpusContext,
    chunk_legal_units,
    deduplicate_chunks,
)
from app.ingestion.ingestion_service import run_ingestion_pipeline
from app.ingestion.pdf_loader import extract_pdf_pages
from app.ingestion.text_cleaner import clean_legal_text
from app.parsing.legal_parser import CleanedPage, parse_legal_pages
from scripts.extract_pdf import main as extract_pdf_cli_main


def _create_sample_pdf(path: Path, pages: list[str]) -> Path:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text, fontsize=11)
    doc.save(path)
    doc.close()
    return path


def _sample_context() -> ChunkCorpusContext:
    return ChunkCorpusContext(
        instrument_id="CPA_2019",
        provision_id="CPA_2019::SEC_34",
        provision_version_id="ver-34-1",
        source_document_id="SRC-CPA-2019-GAZETTE",
        corpus_release_id="rel-v1",
        corpus_release_tag="cpa-corpus-v1.0.0",
        legal_status="HISTORICAL",
        valid_from=date(2020, 7, 20),
        valid_to=date(2021, 12, 30),
    )


def test_pdf_extraction_handles_text_empty_pages_and_headers(tmp_path: Path) -> None:
    header = "THE GAZETTE OF INDIA EXTRAORDINARY"
    footer = "MINISTRY OF LAW AND JUSTICE"
    pdf_path = _create_sample_pdf(
        tmp_path / "cpa_sample.pdf",
        [
            f"{header}\nCHAPTER IV\n34. Jurisdiction of District Commission.—(1) Subject to...\n1\n{footer}",
            f"{header}\n(2) A complaint shall be instituted in a District Commission.\n2\n{footer}",
            "",  # Empty page
            f"{header}\n107. Repeal and savings.—(1) The Consumer Protection Act, 1986 is hereby repealed.\n4\n{footer}",
        ],
    )

    result = extract_pdf_pages(pdf_path, document_id="SRC-CPA-2019")
    assert result.status == "PARTIAL"
    assert result.total_pages == 4
    assert result.pages[0].extraction_status == "SUCCESS"
    assert result.pages[2].extraction_status == "EMPTY"
    assert "Empty page" in result.pages[2].extraction_warnings[0]
    assert header in result.repeated_headers_footers
    assert footer in result.repeated_headers_footers


def test_pdf_extraction_handles_broken_and_missing_pdf(tmp_path: Path) -> None:
    missing_res = extract_pdf_pages(tmp_path / "does_not_exist.pdf", document_id="DOC-1")
    assert missing_res.status == "FAILED"
    assert missing_res.total_pages == 0

    broken_path = tmp_path / "broken.pdf"
    broken_path.write_bytes(b"not a real pdf binary stream")
    broken_res = extract_pdf_pages(broken_path, document_id="DOC-2")
    assert broken_res.status == "FAILED"
    assert broken_res.warnings


def test_text_cleaner_preserves_legal_meaning_and_removes_headers() -> None:
    raw = (
        "THE GAZETTE OF INDIA EXTRAORDINARY\n"
        "34.  Jurisdiction of District Commission.—\n"
        "(1)\u00a0Subject to the other provisions of Act No. 35 of 2019,\n"
        "(a) the complainant resides;\n"
        "Page 18 of 54\n"
        "MINISTRY OF LAW AND JUSTICE\n"
    )
    cleaned = clean_legal_text(
        raw,
        repeated_headers_footers=[
            "THE GAZETTE OF INDIA EXTRAORDINARY",
            "MINISTRY OF LAW AND JUSTICE",
        ],
    )
    assert "THE GAZETTE OF INDIA EXTRAORDINARY" not in cleaned
    assert "Page 18 of 54" not in cleaned
    assert "34. Jurisdiction of District Commission.—" in cleaned
    assert "(1) Subject to the other provisions of Act No. 35 of 2019," in cleaned
    assert "(a) the complainant resides;" in cleaned


def test_legal_parser_detects_chapters_sections_subsections_rules_schedules_and_unparsed() -> None:
    pages = [
        CleanedPage(
            page_number=1,
            text=(
                "Preamble note without section identifier.\n"
                "CHAPTER IV - CONSUMER DISPUTES REDRESSAL COMMISSION\n"
                "34. Jurisdiction of District Commission.—(1) Subject to the other provisions of this Act.\n"
                "(1) The District Commission shall have jurisdiction.\n"
                "(a) where the opposite party resides.\n"
                "Rule 3. Jurisdiction of District Commission.—\n"
                "(1) Fifty lakh rupees.\n"
                "FIRST SCHEDULE\n"
                "List of specified items."
            ),
        )
    ]
    units = parse_legal_pages(pages)
    assert units[0].unit_type == "UNPARSED"
    assert units[0].section_or_rule is None
    assert units[0].parsed_confidently is False

    sec = units[1]
    assert sec.unit_type == "SECTION"
    assert sec.chapter == "Chapter IV - CONSUMER DISPUTES REDRESSAL COMMISSION"
    assert sec.section_or_rule == "Section 34"
    assert sec.heading == "Jurisdiction of District Commission"
    assert "(1)" in sec.subsections
    assert "(a)" in sec.subsections

    rule = units[2]
    assert rule.unit_type == "RULE"
    assert rule.section_or_rule == "Rule 3"

    sched = units[3]
    assert sched.unit_type == "SCHEDULE"
    assert sched.section_or_rule == "Schedule FIRST"


def test_chunking_preserves_metadata_boundaries_and_stable_ids() -> None:
    pages = [
        CleanedPage(
            page_number=18,
            text=(
                "34. Jurisdiction of District Commission.—\n"
                "(1) Subject to the other provisions of this Act, the District Commission shall have jurisdiction.\n"
                "(2) A complaint shall be instituted in a District Commission within local limits.\n"
                "(a) the opposite party resides; or\n"
                "(b) the cause of action wholly or in part arises."
            ),
        )
    ]
    units = parse_legal_pages(pages)
    ctx = _sample_context()

    chunks_run_1 = chunk_legal_units(units, ctx, max_chunk_chars=1500)
    chunks_run_2 = chunk_legal_units(units, ctx, max_chunk_chars=1500)

    assert len(chunks_run_1) == 1
    chunk = chunks_run_1[0]
    assert chunk.chunk_id == chunks_run_2[0].chunk_id
    assert chunk.instrument_id == "CPA_2019"
    assert chunk.provision_id == "CPA_2019::SEC_34"
    assert chunk.provision_version_id == "ver-34-1"
    assert chunk.source_document_id == "SRC-CPA-2019-GAZETTE"
    assert chunk.corpus_release_tag == "cpa-corpus-v1.0.0"
    assert chunk.valid_from == date(2020, 7, 20)
    assert chunk.valid_to == date(2021, 12, 30)
    assert chunk.legal_status == "HISTORICAL"
    assert chunk.page_start == 18
    assert "(1)" in chunk.subsections and "(2)" in chunk.subsections

    # Duplicate ingestion deduplication
    combined = deduplicate_chunks(chunks_run_1 + chunks_run_2)
    assert len(combined) == 1


def test_oversized_section_splits_with_parent_context() -> None:
    long_sub_1 = "(1) " + ("A" * 120)
    long_sub_2 = "(2) " + ("B" * 120)
    pages = [
        CleanedPage(
            page_number=5,
            text=f"34. Jurisdiction of District Commission.—\n{long_sub_1}\n{long_sub_2}",
        )
    ]
    units = parse_legal_pages(pages)
    chunks = chunk_legal_units(units, _sample_context(), max_chunk_chars=180, overlap_chars=20)
    assert len(chunks) >= 2
    assert all(c.section_or_rule == "Section 34" for c in chunks)
    assert chunks[1].text.startswith("Section 34")


def test_cli_inspection_script_creates_report(tmp_path: Path) -> None:
    pdf_path = _create_sample_pdf(
        tmp_path / "rules_2021.pdf",
        ["Rule 3. Jurisdiction of District Commission.—\n(1) Fifty lakh rupees."],
    )
    report_path = tmp_path / "out" / "report.json"

    exit_code = extract_pdf_cli_main(
        [
            "--pdf",
            str(pdf_path),
            "--document-id",
            "SRC-CP-RULES-2021",
            "--instrument-id",
            "CP_JURISDICTION_RULES_2021",
            "--unit-mode",
            "RULE",
            "--output",
            str(report_path),
        ]
    )
    assert exit_code == 0
    assert report_path.exists()
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["document_id"] == "SRC-CP-RULES-2021"
    assert data["chunks_count"] == 1
    assert data["chunks"][0]["section_or_rule"] == "Rule 3"
