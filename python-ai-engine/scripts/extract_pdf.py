"""
scripts/extract_pdf.py

CLI inspection tool for Phase 3 legal document ingestion:
- Processes one PDF
- Extracts text, cleans it, parses legal units, and produces legal chunks
- Displays chunk IDs and metadata
- Saves a JSON inspection report
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure python-ai-engine/ is on sys.path when invoked as a script
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.chunking.legal_chunker import ChunkCorpusContext
from app.ingestion.ingestion_service import run_ingestion_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect JuRA PDF extraction, legal parsing, and chunking."
    )
    parser.add_argument("--pdf", required=True, help="Path to the PDF file to inspect")
    parser.add_argument("--document-id", required=True, help="Source document ID")
    parser.add_argument("--instrument-id", default="UNASSIGNED_INSTRUMENT", help="Instrument ID")
    parser.add_argument("--provision-id", default="UNASSIGNED_PROVISION", help="Provision ID")
    parser.add_argument(
        "--provision-version-id", default="UNASSIGNED_VERSION", help="Provision version ID"
    )
    parser.add_argument("--release-id", default="UNASSIGNED_RELEASE", help="Corpus release ID")
    parser.add_argument("--release-tag", default="draft-inspection", help="Corpus release tag")
    parser.add_argument("--legal-status", default="UNKNOWN", help="Legal status")
    parser.add_argument(
        "--unit-mode",
        choices=["SECTION", "RULE"],
        default="SECTION",
        help="Default numbered unit type (SECTION or RULE)",
    )
    parser.add_argument(
        "--max-chunk-chars", type=int, default=1500, help="Max characters per chunk"
    )
    parser.add_argument(
        "--output",
        default="inspection_report.json",
        help="Output path for the JSON inspection report",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    context = ChunkCorpusContext(
        instrument_id=args.instrument_id,
        provision_id=args.provision_id,
        provision_version_id=args.provision_version_id,
        source_document_id=args.document_id,
        corpus_release_id=args.release_id,
        corpus_release_tag=args.release_tag,
        legal_status=args.legal_status,
    )

    report = run_ingestion_pipeline(
        file_path=args.pdf,
        context=context,
        default_numbered_unit=args.unit_mode,
        max_chunk_chars=args.max_chunk_chars,
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    print(f"Document ID      : {report.document_id}")
    print(f"Extraction Status: {report.extraction_status}")
    print(f"Total Pages      : {report.total_pages}")
    print(f"Parsed Units     : {report.parsed_units_count} (unparsed={report.unparsed_units_count})")
    print(f"Chunks Created   : {report.chunks_count}")
    for chunk in report.chunks:
        print(
            f"  - {chunk.chunk_id[:16]}... | {chunk.unit_type} | "
            f"{chunk.section_or_rule or 'UNPARSED'} | pp.{chunk.page_start}-{chunk.page_end} | "
            f"subsections={chunk.subsections}"
        )
    print(f"Report saved to  : {output_path}")
    return 0 if report.extraction_status != "FAILED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
