"""
app/ingestion/vector_ingestion_service.py

Phase 4 ingestion and verification pipeline:
Phase 3 LegalChunk list (or PDF via run_ingestion_pipeline)
  -> Chunk validation & provenance check (explicit rejection reporting)
  -> Batched embedding generation & dimension verification
  -> Deterministic Qdrant point IDs & provenance payloads
  -> Collection validation/creation & per-batch upsert with failure tracking
  -> Strict post-upsert verification (every expected point ID, payload fields,
     vector dimensions, and release/document-scoped point count)
  -> Optional, explicitly authorized release/document stale-vector reconciliation
  -> Structured VectorIngestionReport
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal, Optional, Sequence

from pydantic import BaseModel, Field
from qdrant_client.models import PointStruct

from app.chunking.legal_chunker import ChunkCorpusContext, LegalChunk
from app.embeddings.embedding_service import EmbeddingModelInfo, EmbeddingService
from app.ingestion.chunk_registration_client import (
    ChunkRegistrationClient,
    JavaChunkRegistrationClient,
)
from app.ingestion.ingestion_service import IngestionInspectionReport, run_ingestion_pipeline
from app.vectorstore.qdrant_service import (
    QdrantVectorStoreService,
    build_chunk_payload,
    compute_qdrant_point_id,
)

logger = logging.getLogger(__name__)

_PLACEHOLDER_PREFIXES = ("UNASSIGNED_", "UNRESOLVED_")

# Process-local registry preventing concurrent replacement races on the same
# (corpus_release_id, document_id) within a single Python process.
# NOTE: This lock is process-local only; multi-worker/multi-process deployments
# require an external distributed lock (e.g., PostgreSQL advisory lock).
_REPLACEMENT_LOCK_GUARD = threading.Lock()
_ACTIVE_REPLACEMENT_SCOPES: set[tuple[str, str]] = set()


class ReplacementLockError(RuntimeError):
    """Raised when a replacement lock for (release_id, document_id) is already held."""


@contextmanager
def acquire_replacement_lock(release_id: str, document_id: str) -> Iterator[None]:
    """Acquire a process-local non-blocking lock for (release_id, document_id)."""
    scope = (release_id, document_id)
    with _REPLACEMENT_LOCK_GUARD:
        if scope in _ACTIVE_REPLACEMENT_SCOPES:
            raise ReplacementLockError(
                f"Concurrent replacement already in progress for ({release_id}::{document_id}) "
                "[process-local lock]"
            )
        _ACTIVE_REPLACEMENT_SCOPES.add(scope)
    try:
        yield
    finally:
        with _REPLACEMENT_LOCK_GUARD:
            _ACTIVE_REPLACEMENT_SCOPES.discard(scope)
_VERIFIED_PAYLOAD_FIELDS = (
    "chunk_id",
    "instrument_id",
    "provision_id",
    "provision_version_id",
    "document_id",
    "corpus_release_id",
    "legal_status",
    "section_number",
    "page_start",
    "page_end",
)


class RejectedChunkRecord(BaseModel):
    """Details of a chunk rejected during Phase 4 pre-embedding validation."""

    index: int
    chunk_id: Optional[str] = None
    reason: str


class FailedChunkRecord(BaseModel):
    """Details of a chunk that failed during upsert or verification."""

    chunk_id: str
    point_id: str
    reason: str


class VectorIngestionReport(BaseModel):
    """Structured report produced by the Phase 4 vector ingestion workflow."""

    status: Literal["SUCCESS", "PARTIAL", "FAILED"]
    collection_name: str
    embedding_model: Optional[EmbeddingModelInfo] = None
    total_chunks_received: int = 0
    valid_chunks_count: int = 0
    expected_count: int = 0
    rejected_chunks_count: int = 0
    rejected_chunks: list[RejectedChunkRecord] = Field(default_factory=list)
    postgresql_registered_count: int = 0
    postgresql_already_existing_count: int = 0
    upserted_count: int = 0
    verified_count: int = 0
    failed_count: int = 0
    failed_chunks: list[FailedChunkRecord] = Field(default_factory=list)
    failed_vector_chunk_ids: list[str] = Field(default_factory=list)
    retry_vector_upsert_safe: bool = False
    scoped_verified_point_counts: dict[str, int] = Field(default_factory=dict)
    reconciled_stale_points_deleted: int = 0
    verification_passed: bool = False
    verification_errors: list[str] = Field(default_factory=list)
    phase3_extraction_status: Optional[str] = None
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def _is_missing_or_placeholder(value: Optional[str]) -> bool:
    if not value or not value.strip():
        return True
    upper = value.strip().upper()
    return any(upper.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES)


def validate_chunk_for_embedding(chunk: LegalChunk) -> list[str]:
    """
    Validate required Phase 3 LegalChunk provenance and text fields.
    Rejects unresolved/ambiguous provenance or placeholder identifiers.
    """
    errors: list[str] = []
    if chunk.provenance_status != "RESOLVED":
        errors.append(
            chunk.provenance_error or f"provenance_status is {chunk.provenance_status}"
        )
    if _is_missing_or_placeholder(chunk.chunk_id):
        errors.append("chunk_id is required")
    if _is_missing_or_placeholder(chunk.instrument_id):
        errors.append("instrument_id is required")
    if _is_missing_or_placeholder(chunk.provision_id):
        errors.append("provision_id is required (unresolved or placeholder)")
    if _is_missing_or_placeholder(chunk.provision_version_id):
        errors.append("provision_version_id is required (unresolved or placeholder)")
    if _is_missing_or_placeholder(chunk.source_document_id):
        errors.append("source_document_id is required")
    if _is_missing_or_placeholder(chunk.corpus_release_id):
        errors.append("corpus_release_id is required")
    if chunk.page_start < 1 or chunk.page_end < chunk.page_start:
        errors.append(f"invalid page range: {chunk.page_start}-{chunk.page_end}")
    if not chunk.text or not chunk.text.strip():
        errors.append("chunk text is empty")
    return errors


def _verify_upserted_points(
    expected_points: Sequence[PointStruct],
    expected_dimension: int,
    qdrant_service: QdrantVectorStoreService,
    collection_name: str,
    verify_batch_size: int,
) -> tuple[int, list[FailedChunkRecord], list[str], dict[str, int]]:
    """
    Verify EVERY expected point ID in bounded batches:
    - Confirm existence
    - Compare key payload fields against expected metadata
    - Check vector dimension when returned
    - Verify release/document-scoped point counts
    """
    expected_by_id: dict[str, PointStruct] = {str(p.id): p for p in expected_points}
    all_expected_ids = list(expected_by_id.keys())

    retrieved_by_id: dict[str, dict[str, Any]] = {}
    verification_errors: list[str] = []
    failed_records: list[FailedChunkRecord] = []

    for start in range(0, len(all_expected_ids), verify_batch_size):
        batch_ids = all_expected_ids[start : start + verify_batch_size]
        records = qdrant_service.get_points_by_ids(
            batch_ids,
            collection_name=collection_name,
            with_payload=True,
            with_vectors=True,
        )
        for rec in records:
            retrieved_by_id[rec["id"]] = rec

    verified_count = 0
    for pid, expected_point in expected_by_id.items():
        expected_payload = dict(expected_point.payload or {})
        chunk_id = str(expected_payload.get("chunk_id", ""))
        rec = retrieved_by_id.get(pid)
        if rec is None:
            msg = f"Expected point '{pid}' (chunk_id='{chunk_id}') missing after upsert"
            verification_errors.append(msg)
            failed_records.append(FailedChunkRecord(chunk_id=chunk_id, point_id=pid, reason=msg))
            continue

        actual_payload = rec.get("payload") or {}
        mismatched_fields: list[str] = []
        for field in _VERIFIED_PAYLOAD_FIELDS:
            if actual_payload.get(field) != expected_payload.get(field):
                mismatched_fields.append(
                    f"{field}: expected={expected_payload.get(field)!r}, actual={actual_payload.get(field)!r}"
                )

        if mismatched_fields:
            msg = f"Payload mismatch for point '{pid}': {'; '.join(mismatched_fields)}"
            verification_errors.append(msg)
            failed_records.append(FailedChunkRecord(chunk_id=chunk_id, point_id=pid, reason=msg))
            continue

        vec = rec.get("vector")
        if vec is not None:
            if isinstance(vec, dict) or len(vec) != expected_dimension:
                actual_len = len(vec) if not isinstance(vec, dict) else "named_dict"
                msg = f"Vector dimension mismatch for point '{pid}': expected {expected_dimension}, got {actual_len}"
                verification_errors.append(msg)
                failed_records.append(FailedChunkRecord(chunk_id=chunk_id, point_id=pid, reason=msg))
                continue

        verified_count += 1

    # Scoped point count check per (corpus_release_id, document_id)
    scope_expected: dict[tuple[str, str], set[str]] = {}
    for pid, pt in expected_by_id.items():
        pl = dict(pt.payload or {})
        key = (str(pl["corpus_release_id"]), str(pl["document_id"]))
        scope_expected.setdefault(key, set()).add(pid)

    scoped_counts: dict[str, int] = {}
    for (release_id, doc_id), pids in scope_expected.items():
        scoped_count = qdrant_service.count_points(
            collection_name=collection_name,
            filters={"corpus_release_id": release_id, "document_id": doc_id},
        )
        scope_label = f"{release_id}::{doc_id}"
        scoped_counts[scope_label] = scoped_count
        if scoped_count < len(pids):
            verification_errors.append(
                f"Scoped point count for ({scope_label}) is {scoped_count}, expected at least {len(pids)}"
            )

    return verified_count, failed_records, verification_errors, scoped_counts


def ingest_chunks_to_qdrant(
    chunks: Sequence[LegalChunk],
    embedding_service: EmbeddingService,
    qdrant_service: QdrantVectorStoreService,
    collection_name: Optional[str] = None,
    batch_size: Optional[int] = None,
    verify_batch_size: int = 100,
    phase3_extraction_status: Optional[str] = None,
    confirm_replace_release_document: bool = False,
    replace_release_id: Optional[str] = None,
    replace_document_id: Optional[str] = None,
    registration_client: Optional[ChunkRegistrationClient] = None,
) -> VectorIngestionReport:
    """
    Execute the Phase 4 vector ingestion and strict verification workflow.

    Release-aware stale-vector reconciliation ONLY runs when:
      1. `confirm_replace_release_document` is True,
      2. `replace_release_id` and `replace_document_id` are explicitly provided
         and match the single (corpus_release_id, source_document_id) in the batch, AND
      3. Ingestion and strict verification succeeded with 0 failed/rejected chunks.
    """
    target_collection = collection_name or qdrant_service._settings.QDRANT_COLLECTION_NAME
    chunk_list = list(chunks)

    valid_chunks: list[LegalChunk] = []
    rejected: list[RejectedChunkRecord] = []

    for idx, chunk in enumerate(chunk_list):
        if not isinstance(chunk, LegalChunk):
            rejected.append(
                RejectedChunkRecord(index=idx, reason="Item is not a LegalChunk instance")
            )
            continue
        errs = validate_chunk_for_embedding(chunk)
        if errs:
            rejected.append(
                RejectedChunkRecord(
                    index=idx,
                    chunk_id=chunk.chunk_id,
                    reason="; ".join(errs),
                )
            )
        else:
            valid_chunks.append(chunk)

    if not valid_chunks:
        return VectorIngestionReport(
            status="FAILED",
            collection_name=target_collection,
            total_chunks_received=len(chunk_list),
            valid_chunks_count=0,
            expected_count=0,
            rejected_chunks_count=len(rejected),
            rejected_chunks=rejected,
            failed_count=len(rejected),
            verification_passed=False,
            verification_errors=["No valid chunks available for embedding and upsert"],
            phase3_extraction_status=phase3_extraction_status,
        )

    # Temporarily disable Qdrant-only replacement until PostgreSQL legal_chunks reconciliation exists
    if confirm_replace_release_document:
        return VectorIngestionReport(
            status="FAILED",
            collection_name=target_collection,
            total_chunks_received=len(chunk_list),
            valid_chunks_count=len(valid_chunks),
            expected_count=0,
            rejected_chunks_count=len(rejected),
            rejected_chunks=rejected,
            failed_count=len(rejected) + len(valid_chunks),
            reconciled_stale_points_deleted=0,
            verification_passed=False,
            verification_errors=[
                "Replacement (confirm_replace_release_document=True) is temporarily disabled "
                "until authoritative PostgreSQL legal_chunks reconciliation is implemented."
            ],
            phase3_extraction_status=phase3_extraction_status,
        )

    return _execute_ingest_and_verify(
        chunk_list=chunk_list,
        valid_chunks=valid_chunks,
        rejected=rejected,
        target_collection=target_collection,
        embedding_service=embedding_service,
        qdrant_service=qdrant_service,
        batch_size=batch_size,
        verify_batch_size=verify_batch_size,
        phase3_extraction_status=phase3_extraction_status,
        confirm_replace_release_document=False,
        replace_release_id=None,
        replace_document_id=None,
        registration_client=registration_client,
    )


def _execute_ingest_and_verify(
    *,
    chunk_list: list[LegalChunk],
    valid_chunks: list[LegalChunk],
    rejected: list[RejectedChunkRecord],
    target_collection: str,
    embedding_service: EmbeddingService,
    qdrant_service: QdrantVectorStoreService,
    batch_size: Optional[int],
    verify_batch_size: int,
    phase3_extraction_status: Optional[str],
    confirm_replace_release_document: bool,
    replace_release_id: Optional[str],
    replace_document_id: Optional[str],
    registration_client: Optional[ChunkRegistrationClient] = None,
) -> VectorIngestionReport:
    # Ensure/validate collection before generating/upserting vectors
    qdrant_service.ensure_collection(target_collection)
    model_info = embedding_service.model_info

    # Embed valid chunks in batches
    texts = [chunk.text for chunk in valid_chunks]
    vectors = embedding_service.embed_texts(texts, batch_size=batch_size)

    # Build deterministic Qdrant points & provenance payloads (deduplicate by point ID)
    points_by_id: dict[str, PointStruct] = {}
    unique_chunks_with_pids: dict[str, tuple[LegalChunk, str]] = {}
    for chunk, vector in zip(valid_chunks, vectors):
        point_id = compute_qdrant_point_id(chunk.chunk_id)
        payload = build_chunk_payload(chunk, embedding_info=model_info)
        points_by_id[point_id] = PointStruct(id=point_id, vector=vector, payload=payload)
        unique_chunks_with_pids[point_id] = (chunk, point_id)

    points = list(points_by_id.values())
    expected_count = len(points)
    effective_batch = batch_size or model_info.batch_size

    # Step 3-4: Register authoritative chunks with Java/PostgreSQL BEFORE Qdrant upsert
    active_reg_client = registration_client or JavaChunkRegistrationClient(qdrant_service._settings)
    chunks_by_release: dict[str, list[tuple[LegalChunk, str]]] = {}
    for chunk, pid in unique_chunks_with_pids.values():
        chunks_by_release.setdefault(chunk.corpus_release_id, []).append((chunk, pid))

    pg_registered_total = 0
    pg_existing_total = 0
    try:
        for rel_id, rel_items in chunks_by_release.items():
            reg_res = active_reg_client.register_chunks(
                corpus_release_id=rel_id,
                chunks_with_point_ids=rel_items,
                batch_size=effective_batch,
            )
            pg_registered_total += len(reg_res.registered_chunk_ids)
            pg_existing_total += len(reg_res.already_existing_chunk_ids)
    except Exception as exc:
        err_msg = f"Authoritative Java/PostgreSQL chunk registration failed; aborting Qdrant upsert: {exc}"
        logger.error(err_msg)
        return VectorIngestionReport(
            status="FAILED",
            collection_name=target_collection,
            embedding_model=model_info,
            total_chunks_received=len(chunk_list),
            valid_chunks_count=len(valid_chunks),
            expected_count=expected_count,
            rejected_chunks_count=len(rejected),
            rejected_chunks=rejected,
            postgresql_registered_count=pg_registered_total,
            postgresql_already_existing_count=pg_existing_total,
            upserted_count=0,
            verified_count=0,
            failed_count=len(rejected) + expected_count,
            verification_passed=False,
            verification_errors=[err_msg],
            phase3_extraction_status=phase3_extraction_status,
        )

    # Step 5: Upsert points in Qdrant with per-batch failure handling
    upserted_points: list[PointStruct] = []
    failed_chunks: list[FailedChunkRecord] = []
    failed_vector_chunk_ids: list[str] = []
    upsert_errors: list[str] = []

    for start in range(0, len(points), effective_batch):
        batch_points = points[start : start + effective_batch]
        try:
            qdrant_service.upsert_points(batch_points, collection_name=target_collection)
            upserted_points.extend(batch_points)
        except Exception as exc:
            err_msg = f"Upsert batch starting at {start} failed (PostgreSQL records preserved): {exc}"
            logger.error(err_msg)
            upsert_errors.append(err_msg)
            for pt in batch_points:
                cid = str((pt.payload or {}).get("chunk_id", ""))
                failed_chunks.append(
                    FailedChunkRecord(chunk_id=cid, point_id=str(pt.id), reason=str(exc))
                )
                if cid:
                    failed_vector_chunk_ids.append(cid)

    # Strict verification of every upserted point
    verified_count = 0
    verify_failed: list[FailedChunkRecord] = []
    verification_errors = list(upsert_errors)
    scoped_counts: dict[str, int] = {}

    if upserted_points:
        verified_count, verify_failed, v_errs, scoped_counts = _verify_upserted_points(
            expected_points=upserted_points,
            expected_dimension=model_info.dimension,
            qdrant_service=qdrant_service,
            collection_name=target_collection,
            verify_batch_size=max(1, verify_batch_size),
        )
        failed_chunks.extend(verify_failed)
        verification_errors.extend(v_errs)

    verification_passed = (
        len(verification_errors) == 0
        and len(failed_chunks) == 0
        and verified_count == expected_count
    )

    if verified_count == 0 and expected_count > 0:
        status: Literal["SUCCESS", "PARTIAL", "FAILED"] = "FAILED"
    elif not verification_passed or rejected:
        status = "PARTIAL"
    else:
        status = "SUCCESS"

    # Release-aware stale-vector reconciliation (ONLY when explicitly authorized and 100% verified)
    reconciled_deleted = 0
    if confirm_replace_release_document:
        if status != "SUCCESS" or not verification_passed:
            logger.warning(
                "Skipping stale-vector reconciliation because ingestion status=%s, verification_passed=%s",
                status,
                verification_passed,
            )
        else:
            scopes = {
                (chunk.corpus_release_id, chunk.source_document_id) for chunk in valid_chunks
            }
            if (
                not replace_release_id
                or not replace_document_id
                or scopes != {(replace_release_id, replace_document_id)}
            ):
                verification_errors.append(
                    "Stale-vector reconciliation refused: replace_release_id/replace_document_id "
                    f"({replace_release_id!r}, {replace_document_id!r}) does not match batch scope {scopes}"
                )
                status = "PARTIAL"
                verification_passed = False
            else:
                existing_ids = qdrant_service.list_point_ids_by_filter(
                    filters={
                        "corpus_release_id": replace_release_id,
                        "document_id": replace_document_id,
                    },
                    collection_name=target_collection,
                )
                obsolete_ids = [pid for pid in existing_ids if pid not in points_by_id]
                if obsolete_ids:
                    reconciled_deleted = qdrant_service.delete_points_by_ids(
                        obsolete_ids, collection_name=target_collection
                    )
                    scoped_counts[f"{replace_release_id}::{replace_document_id}"] = (
                        qdrant_service.count_points(
                            collection_name=target_collection,
                            filters={
                                "corpus_release_id": replace_release_id,
                                "document_id": replace_document_id,
                            },
                        )
                    )

    return VectorIngestionReport(
        status=status,
        collection_name=target_collection,
        embedding_model=model_info,
        total_chunks_received=len(chunk_list),
        valid_chunks_count=len(valid_chunks),
        expected_count=expected_count,
        rejected_chunks_count=len(rejected),
        rejected_chunks=rejected,
        postgresql_registered_count=pg_registered_total,
        postgresql_already_existing_count=pg_existing_total,
        upserted_count=len(upserted_points),
        verified_count=verified_count,
        failed_count=len(rejected) + len(failed_chunks),
        failed_chunks=failed_chunks,
        failed_vector_chunk_ids=failed_vector_chunk_ids,
        retry_vector_upsert_safe=bool(failed_vector_chunk_ids or not verification_passed),
        scoped_verified_point_counts=scoped_counts,
        reconciled_stale_points_deleted=reconciled_deleted,
        verification_passed=verification_passed,
        verification_errors=verification_errors,
        phase3_extraction_status=phase3_extraction_status,
    )


def ingest_pdf_to_qdrant(
    file_path: str | Path,
    context: ChunkCorpusContext,
    embedding_service: EmbeddingService,
    qdrant_service: QdrantVectorStoreService,
    default_numbered_unit: Literal["SECTION", "RULE"] = "SECTION",
    max_chunk_chars: Optional[int] = None,
    overlap_chars: int = 150,
    collection_name: Optional[str] = None,
    batch_size: Optional[int] = None,
    confirm_replace_release_document: bool = False,
    replace_release_id: Optional[str] = None,
    replace_document_id: Optional[str] = None,
    registration_client: Optional[ChunkRegistrationClient] = None,
) -> tuple[IngestionInspectionReport, VectorIngestionReport]:
    """
    Execute the complete Phase 3 -> Phase 4 workflow:
    PDF -> Phase 3 run_ingestion_pipeline() -> Embeddings -> Java/PostgreSQL -> Qdrant -> Verification.
    """
    effective_max_chars = max_chunk_chars or qdrant_service._settings.MAX_CHUNK_CHARS
    phase3_report = run_ingestion_pipeline(
        file_path=file_path,
        context=context,
        default_numbered_unit=default_numbered_unit,
        max_chunk_chars=effective_max_chars,
        overlap_chars=overlap_chars,
    )

    vector_report = ingest_chunks_to_qdrant(
        chunks=phase3_report.chunks,
        embedding_service=embedding_service,
        qdrant_service=qdrant_service,
        collection_name=collection_name,
        batch_size=batch_size,
        phase3_extraction_status=phase3_report.extraction_status,
        confirm_replace_release_document=confirm_replace_release_document,
        replace_release_id=replace_release_id,
        replace_document_id=replace_document_id,
        registration_client=registration_client,
    )
    return phase3_report, vector_report
