"""
scripts/ingest_vectors.py

Phase 4 CLI for end-to-end legal PDF ingestion into Qdrant:
  PDF -> Phase 3 run_ingestion_pipeline() -> EmbeddingService -> QdrantVectorStoreService -> Verification

Multi-provision PDFs MUST supply `--provision-map <path.json>` exported from
authoritative Java/PostgreSQL records. Format:
  [
    {
      "unit_type": "SECTION",
      "section_or_rule": "Section 1",
      "provision_id": "prov-1",
      "provision_version_id": "ver-1",
      "legal_status": "IN_FORCE",
      "valid_from": "2020-07-20",
      "valid_to": null
    }
  ]
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Optional

# Ensure python-ai-engine/ is on sys.path when invoked directly as a script
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.chunking.legal_chunker import ChunkCorpusContext, load_unit_mappings_file
from app.config.logging import configure_logging
from app.config.settings import load_settings
from app.embeddings.embedding_service import EmbeddingService
from app.ingestion.vector_ingestion_service import ingest_pdf_to_qdrant
from app.utils.exceptions import JuraServiceError
from app.vectorstore.qdrant_service import QdrantVectorStoreService


def _parse_optional_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    return date.fromisoformat(raw)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ingest a legal PDF via Phase 3 chunking into Qdrant with verification."
    )
    parser.add_argument("--pdf", required=True, help="Path to the source legal PDF file")
    parser.add_argument("--document-id", required=True, help="Authoritative source document ID")
    parser.add_argument("--instrument-id", required=True, help="Authoritative instrument ID")
    parser.add_argument("--release-id", required=True, help="Authoritative corpus release ID")
    parser.add_argument("--release-tag", default="draft-ingestion", help="Corpus release tag")
    parser.add_argument(
        "--provision-map",
        default=None,
        help="Path to JSON file mapping (unit_type, section_or_rule) to provision_id & provision_version_id",
    )
    parser.add_argument(
        "--provision-id",
        default=None,
        help="Authoritative provision ID (ONLY for single-provision PDFs without --provision-map)",
    )
    parser.add_argument(
        "--provision-version-id",
        default=None,
        help="Authoritative provision version ID (ONLY for single-provision PDFs without --provision-map)",
    )
    parser.add_argument("--legal-status", default="UNKNOWN", help="Default legal status")
    parser.add_argument("--valid-from", default=None, help="Optional ISO date YYYY-MM-DD")
    parser.add_argument("--valid-to", default=None, help="Optional ISO date YYYY-MM-DD")
    parser.add_argument(
        "--unit-mode",
        choices=["SECTION", "RULE"],
        default="SECTION",
        help="Default numbered legal unit type",
    )
    parser.add_argument(
        "--max-chunk-chars", type=int, default=None, help="Override MAX_CHUNK_CHARS"
    )
    parser.add_argument("--batch-size", type=int, default=None, help="Override EMBEDDING_BATCH_SIZE")
    parser.add_argument(
        "--collection", default=None, help="Override QDRANT_COLLECTION_NAME"
    )
    parser.add_argument(
        "--confirm-replace-release-document",
        action="store_true",
        help="Explicitly authorize deleting stale points for this exact (release-id, document-id) after verified upsert",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional path to save the VectorIngestionReport JSON",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings()
    configure_logging(settings.LOG_LEVEL)

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"ERROR: PDF file not found: {pdf_path}", file=sys.stderr)
        return 1

    unit_mappings = {}
    ambiguous_keys: set[str] = set()
    if args.provision_map:
        map_path = Path(args.provision_map)
        if not map_path.exists():
            print(f"ERROR: Provision map file not found: {map_path}", file=sys.stderr)
            return 1
        try:
            unit_mappings, ambiguous_keys = load_unit_mappings_file(map_path)
        except Exception as exc:
            print(f"ERROR: Invalid provision map file: {exc}", file=sys.stderr)
            return 1
    elif not args.provision_id or not args.provision_version_id:
        print(
            "ERROR: Must provide either --provision-map (for multi-provision PDFs) "
            "or both --provision-id and --provision-version-id (for single-provision PDFs).",
            file=sys.stderr,
        )
        return 1

    context = ChunkCorpusContext(
        instrument_id=args.instrument_id,
        provision_id=args.provision_id,
        provision_version_id=args.provision_version_id,
        source_document_id=args.document_id,
        corpus_release_id=args.release_id,
        corpus_release_tag=args.release_tag,
        legal_status=args.legal_status,
        valid_from=_parse_optional_date(args.valid_from),
        valid_to=_parse_optional_date(args.valid_to),
        unit_mappings=unit_mappings,
        ambiguous_mapping_keys=ambiguous_keys,
    )

    embedding_service = EmbeddingService(settings)
    qdrant_service = QdrantVectorStoreService(settings)

    try:
        phase3_report, vector_report = ingest_pdf_to_qdrant(
            file_path=pdf_path,
            context=context,
            embedding_service=embedding_service,
            qdrant_service=qdrant_service,
            default_numbered_unit=args.unit_mode,
            max_chunk_chars=args.max_chunk_chars,
            collection_name=args.collection,
            batch_size=args.batch_size,
            confirm_replace_release_document=args.confirm_replace_release_document,
            replace_release_id=args.release_id if args.confirm_replace_release_document else None,
            replace_document_id=args.document_id if args.confirm_replace_release_document else None,
        )
    except JuraServiceError as exc:
        print(f"ERROR [{exc.error_code}]: {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: Unexpected failure during vector ingestion: {exc}", file=sys.stderr)
        return 1

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(vector_report.model_dump_json(indent=2), encoding="utf-8")

    print(f"Phase 3 Extraction : {phase3_report.extraction_status} (chunks={phase3_report.chunks_count})")
    print(f"Collection         : {vector_report.collection_name}")
    if vector_report.embedding_model:
        print(
            f"Embedding Model    : {vector_report.embedding_model.model_name} "
            f"(revision={vector_report.embedding_model.revision or 'UNPINNED'}, "
            f"dim={vector_report.embedding_model.dimension})"
        )
        if vector_report.embedding_model.reproducibility_warning:
            print(f"  WARNING: {vector_report.embedding_model.reproducibility_warning}")
    print(
        f"Chunks Summary     : received={vector_report.total_chunks_received}, "
        f"valid={vector_report.valid_chunks_count}, "
        f"expected={vector_report.expected_count}, "
        f"rejected={vector_report.rejected_chunks_count}, "
        f"pg_registered={vector_report.postgresql_registered_count}, "
        f"pg_existing={vector_report.postgresql_already_existing_count}, "
        f"upserted={vector_report.upserted_count}, "
        f"verified={vector_report.verified_count}, "
        f"failed={vector_report.failed_count}"
    )
    print(
        f"Verification       : passed={vector_report.verification_passed}, "
        f"scoped_counts={vector_report.scoped_verified_point_counts}, "
        f"reconciled_deleted={vector_report.reconciled_stale_points_deleted}"
    )
    if vector_report.rejected_chunks:
        for rej in vector_report.rejected_chunks:
            print(f"  REJECTED [idx={rej.index}, chunk_id={rej.chunk_id}]: {rej.reason}")
    if vector_report.failed_chunks:
        for fail in vector_report.failed_chunks:
            print(f"  FAILED [point_id={fail.point_id}, chunk_id={fail.chunk_id}]: {fail.reason}")
    if vector_report.verification_errors:
        for err in vector_report.verification_errors:
            print(f"  VERIFY ERROR: {err}", file=sys.stderr)

    return 0 if vector_report.status == "SUCCESS" and vector_report.verification_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
