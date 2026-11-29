"""
tests/test_vector_pipeline.py

Phase 4 unit tests covering:
- EmbeddingService initialization, single-load reuse, batching, dimension & input validation,
  and model-loading failures (mocked model).
- QdrantVectorStoreService collection validation/creation, deterministic point IDs,
  provenance payload preservation (without duplicating text), upsert/re-ingestion idempotency,
  payload filtering, point retrieval, and connection failures.
- End-to-end Phase 3 -> Phase 4 ingestion pipeline, malformed chunk rejection, verification,
  and CLI execution.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import fitz
import httpx
import numpy as np
import pytest
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

from app.chunking.legal_chunker import (
    ChunkCorpusContext,
    LegalChunk,
    ProvisionUnitMapping,
    load_unit_mappings_file,
    unit_mapping_key,
)
from app.config.settings import Settings
from app.embeddings.embedding_service import EmbeddingService, preprocess_embedding_text
from app.ingestion.chunk_registration_client import (
    ChunkRegistrationBatchResult,
    JavaChunkRegistrationClient,
)
from app.ingestion.vector_ingestion_service import (
    _ACTIVE_REPLACEMENT_SCOPES,
    acquire_replacement_lock,
    ingest_chunks_to_qdrant,
    ingest_pdf_to_qdrant,
    validate_chunk_for_embedding,
)
from app.utils.exceptions import ConfigurationError, DependencyUnavailableError, JuraServiceError
from app.vectorstore.qdrant_service import (
    QdrantVectorStoreService,
    build_chunk_payload,
    compute_qdrant_point_id,
)
from scripts.ingest_vectors import main as ingest_cli_main


class _FakeEmbeddingModel:
    """Deterministic fake SentenceTransformer for offline unit testing."""

    def __init__(self, dim: int = 384, revision: str = "rev-test-1") -> None:
        self._dim = dim
        self.encode_calls: list[tuple[list[str], int, bool]] = []
        self.model_card_data = type("Card", (), {"base_model_revision": revision})()

    def get_sentence_embedding_dimension(self) -> int:
        return self._dim

    def encode(
        self,
        texts: list[str],
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
    ) -> np.ndarray:
        self.encode_calls.append((list(texts), batch_size, normalize_embeddings))
        vectors = []
        for idx, text in enumerate(texts):
            vec = np.zeros(self._dim, dtype=np.float32)
            # Deterministic non-zero vector based on text content
            vec[0] = float(len(text))
            vec[1] = float(sum(ord(c) for c in text[:16]) % 97 + idx + 1)
            if normalize_embeddings:
                norm = float(np.linalg.norm(vec))
                if norm > 0:
                    vec = vec / norm
            vectors.append(vec)
        return np.asarray(vectors, dtype=np.float32)


class _InMemoryRegistrationClient:
    """In-memory stub simulating Java's idempotent /api/internal/chunks/register."""

    def __init__(self) -> None:
        self.registered: dict[str, tuple[str, str]] = {}  # chunk_id -> (release_id, text)

    def register_chunks(self, corpus_release_id, chunks_with_point_ids, batch_size=32):
        reg_ids: list[str] = []
        exist_ids: list[str] = []
        for chunk, _ in chunks_with_point_ids:
            if chunk.chunk_id in self.registered:
                exist_ids.append(chunk.chunk_id)
            else:
                self.registered[chunk.chunk_id] = (corpus_release_id, chunk.text)
                reg_ids.append(chunk.chunk_id)
        return ChunkRegistrationBatchResult(
            corpus_release_id=corpus_release_id,
            registered_chunk_ids=reg_ids,
            already_existing_chunk_ids=exist_ids,
            all_succeeded=True,
        )


def _sample_chunk(
    chunk_id: str = "chunk-sha256-001",
    section_or_rule: str = "Section 2(7)",
    legal_status: str = "IN_FORCE",
    valid_from: date | None = date(2020, 7, 20),
    valid_to: date | None = None,
    text: str = "Consumer means any person who buys any goods for a consideration.",
) -> LegalChunk:
    return LegalChunk(
        chunk_id=chunk_id,
        instrument_id="inst-cpa-2019",
        provision_id="prov-sec-2-7",
        provision_version_id="ver-cpa-2019-sec-2-7-v1",
        source_document_id="doc-cpa-2019-gazette",
        corpus_release_id="rel-2026-01",
        corpus_release_tag="2026.01",
        unit_type="SECTION",
        chapter="CHAPTER I",
        section_or_rule=section_or_rule,
        heading="Definitions",
        subsections=["(7)"],
        page_start=3,
        page_end=3,
        legal_status=legal_status,
        valid_from=valid_from,
        valid_to=valid_to,
        parsed_confidently=True,
        chunk_index=0,
        total_chunks_in_unit=1,
        text=text,
    )


def test_embedding_model_loads_once_and_batches_correctly() -> None:
    settings = Settings(EMBEDDING_DIMENSION=384, EMBEDDING_BATCH_SIZE=2)
    fake_model = _FakeEmbeddingModel(dim=384)
    load_count = 0

    def loader(model_name: str, revision: str | None) -> _FakeEmbeddingModel:
        nonlocal load_count
        load_count += 1
        return fake_model

    service = EmbeddingService(settings=settings, model_loader=loader)
    assert not service.is_loaded()

    vectors = service.embed_texts(
        [
            "  Section 10   District Commission  ",
            "Section 11 State Commission",
            "Section 12 National Commission",
        ]
    )
    single_vec = service.embed_text("Section 13 Jurisdiction")

    assert load_count == 1
    assert service.is_loaded()
    assert service.model_info.dimension == 384
    assert service.model_info.revision == "rev-test-1"
    assert len(vectors) == 3
    assert all(len(v) == 384 for v in vectors)
    assert len(single_vec) == 384
    # 3 texts with batch_size=2 -> 2 encode calls + 1 for embed_text
    assert len(fake_model.encode_calls) == 3
    assert fake_model.encode_calls[0][0][0] == "Section 10 District Commission"
    assert preprocess_embedding_text("  a \n b\t c ") == "a b c"


def test_embedding_validation_rejects_empty_invalid_and_dimension_mismatch() -> None:
    settings = Settings(EMBEDDING_DIMENSION=384)
    fake_model = _FakeEmbeddingModel(dim=384)
    service = EmbeddingService(settings=settings, model=fake_model)

    with pytest.raises(JuraServiceError) as exc_empty:
        service.embed_texts([])
    assert exc_empty.value.error_code == "INVALID_EMBEDDING_INPUT"

    with pytest.raises(JuraServiceError) as exc_ws:
        service.embed_texts(["valid text", "   \n\t  "])
    assert exc_ws.value.error_code == "INVALID_EMBEDDING_INPUT"

    with pytest.raises(JuraServiceError) as exc_type:
        service.embed_texts([123])  # type: ignore[list-item]
    assert exc_type.value.error_code == "INVALID_EMBEDDING_INPUT"

    # Dimension mismatch at model load must raise ConfigurationError
    wrong_dim_model = _FakeEmbeddingModel(dim=768)
    with pytest.raises(ConfigurationError):
        EmbeddingService(settings=settings, model=wrong_dim_model)


def test_embedding_model_load_failure_raises_structured_error() -> None:
    settings = Settings(EMBEDDING_DIMENSION=384)

    def failing_loader(model_name: str, revision: str | None) -> None:
        raise RuntimeError("offline cache miss")

    service = EmbeddingService(settings=settings, model_loader=failing_loader)
    with pytest.raises(JuraServiceError) as exc:
        service.embed_text("Consumer protection")
    assert exc.value.error_code == "EMBEDDING_MODEL_LOAD_ERROR"


def test_deterministic_point_id_and_payload_provenance() -> None:
    chunk = _sample_chunk()
    pid_1 = compute_qdrant_point_id(chunk.chunk_id)
    pid_2 = compute_qdrant_point_id(chunk.chunk_id)
    pid_other = compute_qdrant_point_id("different-chunk-id")

    assert pid_1 == pid_2
    assert pid_1 != pid_other

    payload = build_chunk_payload(chunk)
    assert payload["chunk_id"] == chunk.chunk_id
    assert payload["instrument_id"] == "inst-cpa-2019"
    assert payload["provision_id"] == "prov-sec-2-7"
    assert payload["provision_version_id"] == "ver-cpa-2019-sec-2-7-v1"
    assert payload["document_id"] == "doc-cpa-2019-gazette"
    assert payload["section_number"] == "Section 2(7)"
    assert payload["page_number"] == 3
    assert payload["legal_status"] == "IN_FORCE"
    assert payload["corpus_release_id"] == "rel-2026-01"
    assert payload["valid_from"] == "2020-07-20"
    assert payload["valid_to"] is None
    # Authoritative legal text must NOT be duplicated in Qdrant payload
    assert "text" not in payload


def test_qdrant_collection_validation_mismatch_refuses_overwrite() -> None:
    settings = Settings(
        EMBEDDING_DIMENSION=384,
        QDRANT_COLLECTION_NAME="jura_test_chunks",
        QDRANT_DISTANCE_METRIC="Cosine",
    )
    mem_client = QdrantClient(":memory:")
    mem_client.create_collection(
        collection_name="jura_test_chunks",
        vectors_config=VectorParams(size=768, distance=Distance.COSINE),
    )

    qdrant_service = QdrantVectorStoreService(settings=settings, client=mem_client)
    with pytest.raises(ConfigurationError) as exc:
        qdrant_service.ensure_collection()
    assert "mismatch" in exc.value.message.lower()
    # Verify existing collection was NOT overwritten
    assert mem_client.get_collection("jura_test_chunks").config.params.vectors.size == 768  # type: ignore[union-attr]


def test_qdrant_idempotent_reingestion_filtering_and_retrieval() -> None:
    settings = Settings(
        EMBEDDING_DIMENSION=64,
        EMBEDDING_BATCH_SIZE=2,
        QDRANT_COLLECTION_NAME="jura_unit_chunks",
        QDRANT_DISTANCE_METRIC="Cosine",
    )
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    qdrant_service = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))

    chunk_1 = _sample_chunk(
        chunk_id="chunk-1",
        section_or_rule="Section 2(7)",
        legal_status="IN_FORCE",
        text="Consumer means any person who buys goods for consideration.",
    )
    chunk_2 = _sample_chunk(
        chunk_id="chunk-2",
        section_or_rule="Section 34",
        legal_status="AMENDED",
        text="District Commission shall have jurisdiction up to one crore rupees.",
    )

    reg_client = _InMemoryRegistrationClient()
    report_1 = ingest_chunks_to_qdrant(
        [chunk_1, chunk_2],
        embedding_service=emb_service,
        qdrant_service=qdrant_service,
        registration_client=reg_client,
    )
    assert report_1.status == "SUCCESS"
    assert report_1.postgresql_registered_count == 2
    assert report_1.upserted_count == 2
    assert report_1.verified_count == 2
    assert report_1.scoped_verified_point_counts["rel-2026-01::doc-cpa-2019-gazette"] == 2
    assert report_1.verification_passed

    # Re-ingest same chunk_1 with updated legal_status metadata -> no duplicate point!
    chunk_1_updated = _sample_chunk(
        chunk_id="chunk-1",
        section_or_rule="Section 2(7)",
        legal_status="SUPERSEDED",
        text="Consumer means any person who buys goods for consideration.",
    )
    report_2 = ingest_chunks_to_qdrant(
        [chunk_1_updated, chunk_2],
        embedding_service=emb_service,
        qdrant_service=qdrant_service,
        registration_client=reg_client,
    )
    assert report_2.status == "SUCCESS"
    assert report_2.verified_count == 2
    assert report_2.scoped_verified_point_counts["rel-2026-01::doc-cpa-2019-gazette"] == 2

    pid_1 = compute_qdrant_point_id("chunk-1")
    retrieved = qdrant_service.get_points_by_ids([pid_1])
    assert len(retrieved) == 1
    assert retrieved[0]["payload"]["legal_status"] == "SUPERSEDED"

    # Search with payload filter
    query_vec = emb_service.embed_text("jurisdiction District Commission")
    hits = qdrant_service.search(
        query_vector=query_vec,
        limit=5,
        filters={"legal_status": "AMENDED"},
    )
    assert len(hits) == 1
    assert hits[0].payload["chunk_id"] == "chunk-2"


def test_qdrant_connection_failure_raises_dependency_unavailable() -> None:
    settings = Settings(EMBEDDING_DIMENSION=384)
    broken_client = MagicMock()
    broken_client.collection_exists.side_effect = ConnectionError("Qdrant refused connection")
    broken_client.get_collections.side_effect = ConnectionError("Qdrant refused connection")

    qdrant_service = QdrantVectorStoreService(settings=settings, client=broken_client)
    assert qdrant_service.health_check() is False

    with pytest.raises(DependencyUnavailableError):
        qdrant_service.ensure_collection()


def test_ingestion_rejects_malformed_chunks_without_silently_skipping() -> None:
    settings = Settings(EMBEDDING_DIMENSION=64, QDRANT_COLLECTION_NAME="jura_partial")
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    qdrant_service = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))

    valid = _sample_chunk(chunk_id="chunk-valid")
    malformed = _sample_chunk(chunk_id="", text="   ")

    report = ingest_chunks_to_qdrant(
        [valid, malformed],
        embedding_service=emb_service,
        qdrant_service=qdrant_service,
        registration_client=_InMemoryRegistrationClient(),
    )
    assert report.status == "PARTIAL"
    assert report.valid_chunks_count == 1
    assert report.rejected_chunks_count == 1
    assert "chunk_id is required" in report.rejected_chunks[0].reason
    assert "chunk text is empty" in report.rejected_chunks[0].reason
    assert report.verified_count == 1
    assert report.verification_passed


def test_end_to_end_pdf_to_qdrant_pipeline_and_cli_error_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_path = tmp_path / "cpa_sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "CHAPTER I\n"
        "Section 1. Short title and commencement.\n"
        "(1) This Act may be called the Consumer Protection Act, 2019.\n"
        "Section 2. Definitions.\n"
        "(1) In this Act, unless the context otherwise requires, consumer means a buyer.\n",
    )
    doc.save(pdf_path)
    doc.close()

    settings = Settings(EMBEDDING_DIMENSION=64, QDRANT_COLLECTION_NAME="jura_pdf_e2e")
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    qdrant_service = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))

    mappings = {
        unit_mapping_key("SECTION", "Section 1"): ProvisionUnitMapping(
            unit_type="SECTION",
            section_or_rule="Section 1",
            provision_id="prov-sec-1",
            provision_version_id="ver-sec-1",
            legal_status="IN_FORCE",
        ),
        unit_mapping_key("SECTION", "Section 2"): ProvisionUnitMapping(
            unit_type="SECTION",
            section_or_rule="Section 2",
            provision_id="prov-sec-2",
            provision_version_id="ver-sec-2",
            legal_status="IN_FORCE",
        ),
    }

    context = ChunkCorpusContext(
        instrument_id="inst-cpa-2019",
        source_document_id="doc-1",
        corpus_release_id="rel-1",
        corpus_release_tag="2026.01",
        legal_status="IN_FORCE",
        unit_mappings=mappings,
    )

    p3_report, v_report = ingest_pdf_to_qdrant(
        file_path=pdf_path,
        context=context,
        embedding_service=emb_service,
        qdrant_service=qdrant_service,
        registration_client=_InMemoryRegistrationClient(),
    )
    assert p3_report.extraction_status == "SUCCESS"
    assert p3_report.chunks_count >= 2
    assert v_report.status == "SUCCESS"
    assert v_report.verification_passed
    assert v_report.verified_count == p3_report.chunks_count

    # CLI returns non-zero exit code when PDF does not exist
    monkeypatch.setenv("ENVIRONMENT", "test")
    exit_code = ingest_cli_main(
        [
            "--pdf",
            str(tmp_path / "missing.pdf"),
            "--document-id",
            "doc-missing",
            "--instrument-id",
            "inst-1",
            "--release-id",
            "rel-1",
            "--provision-id",
            "prov-1",
            "--provision-version-id",
            "ver-1",
        ]
    )
    assert exit_code == 1


def test_multi_provision_pdf_per_unit_mapping_and_unresolved_rejection(tmp_path: Path) -> None:
    pdf_path = tmp_path / "multi_sec.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Section 1. Short title.\n"
        "(1) Consumer Protection Act, 2019.\n"
        "Section 2. Definitions.\n"
        "(1) Consumer definition.\n"
        "Section 3. Act not in derogation.\n"
        "(1) Additional remedies.\n",
    )
    doc.save(pdf_path)
    doc.close()

    map_file = tmp_path / "mappings.json"
    map_file.write_text(
        json.dumps(
            [
                {
                    "unit_type": "SECTION",
                    "section_or_rule": "Section 1",
                    "provision_id": "prov-1",
                    "provision_version_id": "ver-1",
                },
                {
                    "unit_type": "SECTION",
                    "section_or_rule": "Section 2",
                    "provision_id": "prov-2",
                    "provision_version_id": "ver-2",
                },
            ]
        ),
        encoding="utf-8",
    )
    unit_mappings, ambiguous = load_unit_mappings_file(map_file)
    assert not ambiguous

    settings = Settings(EMBEDDING_DIMENSION=64, QDRANT_COLLECTION_NAME="jura_multi_prov")
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    qdrant_service = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))

    # 1. Partial mapping: Section 1 & 2 resolved cleanly, Section 3 rejected as UNRESOLVED
    ctx_mapped = ChunkCorpusContext(
        instrument_id="inst-cpa-2019",
        source_document_id="doc-1",
        corpus_release_id="rel-1",
        corpus_release_tag="2026.01",
        legal_status="IN_FORCE",
        unit_mappings=unit_mappings,
        ambiguous_mapping_keys=ambiguous,
    )
    reg_client = _InMemoryRegistrationClient()
    p3_rep, v_rep = ingest_pdf_to_qdrant(
        pdf_path, ctx_mapped, emb_service, qdrant_service, registration_client=reg_client
    )
    assert p3_rep.chunks_count == 3
    assert v_rep.status == "PARTIAL"
    assert v_rep.valid_chunks_count == 2
    assert v_rep.rejected_chunks_count == 1
    assert "Section 3" in v_rep.rejected_chunks[0].reason

    pid_1 = compute_qdrant_point_id(p3_rep.chunks[0].chunk_id)
    pid_2 = compute_qdrant_point_id(p3_rep.chunks[1].chunk_id)
    fetched = {r["payload"]["section_number"]: r["payload"] for r in qdrant_service.get_points_by_ids([pid_1, pid_2])}
    assert fetched["Section 1"]["provision_id"] == "prov-1"
    assert fetched["Section 2"]["provision_id"] == "prov-2"

    # 2. Global provision_id MUST NOT be applied to multi-provision PDF without unit_mappings
    ctx_global = ChunkCorpusContext(
        instrument_id="inst-cpa-2019",
        provision_id="prov-global",
        provision_version_id="ver-global",
        source_document_id="doc-1",
        corpus_release_id="rel-1",
        corpus_release_tag="2026.01",
        legal_status="IN_FORCE",
    )
    _, v_rep_global = ingest_pdf_to_qdrant(
        pdf_path, ctx_global, emb_service, qdrant_service, registration_client=reg_client
    )
    assert v_rep_global.status == "FAILED"
    assert v_rep_global.valid_chunks_count == 0
    assert v_rep_global.rejected_chunks_count == 3


def test_verification_catches_missing_points_payload_mismatch_and_partial_batch_failure() -> None:
    settings = Settings(EMBEDDING_DIMENSION=64, EMBEDDING_BATCH_SIZE=1, QDRANT_COLLECTION_NAME="jura_verify")
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))

    c1 = _sample_chunk(chunk_id="c1", section_or_rule="Section 1", text="First section text.")
    c2 = _sample_chunk(chunk_id="c2", section_or_rule="Section 2", text="Second section text.")
    pid_1 = compute_qdrant_point_id("c1")
    pid_2 = compute_qdrant_point_id("c2")

    # 1. Missing point even when collection has other points (no unfiltered count false-positive)
    mock_qdrant = MagicMock(spec=QdrantVectorStoreService)
    mock_qdrant._settings = settings
    mock_qdrant.count_points.return_value = 500  # High unrelated collection count
    mock_qdrant.get_points_by_ids.return_value = [
        {"id": pid_1, "payload": build_chunk_payload(c1), "vector": [0.1] * 64}
        # pid_2 missing!
    ]
    reg_client = _InMemoryRegistrationClient()
    rep_missing = ingest_chunks_to_qdrant([c1, c2], emb_service, mock_qdrant, registration_client=reg_client)
    assert not rep_missing.verification_passed
    assert rep_missing.status == "PARTIAL"
    assert rep_missing.verified_count == 1
    assert any(pid_2 in err for err in rep_missing.verification_errors)

    # 2. Incorrect payload metadata detected
    bad_payload = build_chunk_payload(c1)
    bad_payload["provision_version_id"] = "WRONG-VERSION"
    mock_qdrant.get_points_by_ids.return_value = [
        {"id": pid_1, "payload": bad_payload, "vector": [0.1] * 64},
        {"id": pid_2, "payload": build_chunk_payload(c2), "vector": [0.1] * 64},
    ]
    rep_mismatch = ingest_chunks_to_qdrant([c1, c2], emb_service, mock_qdrant, registration_client=reg_client)
    assert not rep_mismatch.verification_passed
    assert any("Payload mismatch" in err for err in rep_mismatch.verification_errors)

    # 3. Partial batch failure (batch 1 succeeds, batch 2 raises)
    mock_qdrant.upsert_points.side_effect = [1, RuntimeError("Qdrant timeout on batch 2")]
    mock_qdrant.get_points_by_ids.return_value = [
        {"id": pid_1, "payload": build_chunk_payload(c1), "vector": [0.1] * 64}
    ]
    mock_qdrant.count_points.return_value = 1
    rep_partial = ingest_chunks_to_qdrant(
        [c1, c2], emb_service, mock_qdrant, batch_size=1, registration_client=reg_client
    )
    assert rep_partial.status == "PARTIAL"
    assert rep_partial.upserted_count == 1
    assert rep_partial.failed_count == 1
    assert not rep_partial.verification_passed


def test_replacement_is_temporarily_disabled_without_destructive_changes() -> None:
    settings = Settings(EMBEDDING_DIMENSION=64, QDRANT_COLLECTION_NAME="jura_reconcile")
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    qdrant_service = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))

    c_v1_old = LegalChunk(
        chunk_id="chunk-v1-old",
        instrument_id="inst-1",
        provision_id="prov-1",
        provision_version_id="ver-1",
        source_document_id="doc-1",
        corpus_release_id="rel-v1",
        corpus_release_tag="v1",
        unit_type="SECTION",
        section_or_rule="Section 1",
        page_start=1,
        page_end=1,
        legal_status="IN_FORCE",
        chunk_index=0,
        total_chunks_in_unit=1,
        text="Initial v1 text.",
    )
    reg_client = _InMemoryRegistrationClient()
    ingest_chunks_to_qdrant([c_v1_old], emb_service, qdrant_service, registration_client=reg_client)

    c_v1_new = c_v1_old.model_copy(update={"chunk_id": "chunk-v1-new", "text": "Corrected v1 text."})
    rep_disabled = ingest_chunks_to_qdrant(
        [c_v1_new],
        emb_service,
        qdrant_service,
        confirm_replace_release_document=True,
        replace_release_id="rel-v1",
        replace_document_id="doc-1",
        registration_client=reg_client,
    )
    assert rep_disabled.status == "FAILED"
    assert rep_disabled.verification_passed is False
    assert rep_disabled.reconciled_stale_points_deleted == 0
    assert "temporarily disabled" in rep_disabled.verification_errors[0].lower()
    # Original Qdrant point and PostgreSQL registration remain intact
    assert qdrant_service.count_points(filters={"corpus_release_id": "rel-v1", "document_id": "doc-1"}) == 1
    assert "chunk-v1-old" in reg_client.registered
    assert "chunk-v1-new" not in reg_client.registered


def test_embedding_revision_reproducibility_warning_and_mismatch() -> None:
    unpinned_settings = Settings(EMBEDDING_DIMENSION=64, EMBEDDING_MODEL_REVISION=None)
    svc_unpinned = EmbeddingService(settings=unpinned_settings, model=_FakeEmbeddingModel(dim=64))
    assert svc_unpinned.model_info.revision_pinned is False
    assert svc_unpinned.model_info.reproducibility_warning is not None

    pinned_settings = Settings(EMBEDDING_DIMENSION=64, EMBEDDING_MODEL_REVISION="rev-test-1")
    svc_pinned = EmbeddingService(settings=pinned_settings, model=_FakeEmbeddingModel(dim=64, revision="rev-test-1"))
    assert svc_pinned.model_info.revision_pinned is True
    assert svc_pinned.model_info.reproducibility_warning is None

    mismatch_settings = Settings(EMBEDDING_DIMENSION=64, EMBEDDING_MODEL_REVISION="expected-sha")
    with pytest.raises(ConfigurationError):
        EmbeddingService(settings=mismatch_settings, model=_FakeEmbeddingModel(dim=64, revision="other-sha"))


def test_unparsed_preamble_never_inherits_single_provision_id(tmp_path: Path) -> None:
    pdf_path = tmp_path / "preamble_plus_one.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "MINISTRY NOTIFICATION PREAMBLE WITHOUT SECTION NUMBER.\n"
        "Section 1. Short title.\n"
        "(1) This Act may be called the Consumer Protection Act, 2019.\n",
    )
    doc.save(pdf_path)
    doc.close()

    settings = Settings(EMBEDDING_DIMENSION=64, QDRANT_COLLECTION_NAME="jura_preamble_test")
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    qdrant_service = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))

    # 1. Single-provision context + UNPARSED preamble: preamble is NOT discarded,
    #    does NOT inherit prov-1, is marked UNRESOLVED, and is rejected by validate_chunk_for_embedding.
    ctx_single = ChunkCorpusContext(
        instrument_id="inst-cpa-2019",
        provision_id="prov-1",
        provision_version_id="ver-1",
        source_document_id="doc-preamble",
        corpus_release_id="rel-1",
        corpus_release_tag="2026.01",
        legal_status="IN_FORCE",
    )
    reg_client = _InMemoryRegistrationClient()
    p3_rep, v_rep = ingest_pdf_to_qdrant(
        pdf_path, ctx_single, emb_service, qdrant_service, registration_client=reg_client
    )
    assert p3_rep.chunks_count == 2
    preamble_chunk = next(c for c in p3_rep.chunks if c.unit_type == "UNPARSED")
    sec_chunk = next(c for c in p3_rep.chunks if c.unit_type == "SECTION")

    assert preamble_chunk.provision_id is None
    assert preamble_chunk.provenance_status == "UNRESOLVED"
    assert validate_chunk_for_embedding(preamble_chunk)
    assert sec_chunk.provision_id == "prov-1"
    assert sec_chunk.provenance_status == "RESOLVED"
    assert v_rep.status == "PARTIAL"
    assert v_rep.valid_chunks_count == 1
    assert v_rep.rejected_chunks_count == 1

    # 2. Explicit reviewed mapping for UNPARSED|UNPARSED IS preserved and accepted
    ctx_explicit = ChunkCorpusContext(
        instrument_id="inst-cpa-2019",
        source_document_id="doc-preamble",
        corpus_release_id="rel-1",
        corpus_release_tag="2026.01",
        legal_status="IN_FORCE",
        unit_mappings={
            unit_mapping_key("UNPARSED", None): ProvisionUnitMapping(
                unit_type="UNPARSED",
                section_or_rule=None,
                provision_id="prov-preamble-reviewed",
                provision_version_id="ver-preamble-reviewed",
            ),
            unit_mapping_key("SECTION", "Section 1"): ProvisionUnitMapping(
                unit_type="SECTION",
                section_or_rule="Section 1",
                provision_id="prov-1",
                provision_version_id="ver-1",
            ),
        },
    )
    _, v_rep_explicit = ingest_pdf_to_qdrant(
        pdf_path, ctx_explicit, emb_service, qdrant_service, registration_client=reg_client
    )
    assert v_rep_explicit.status == "SUCCESS"
    assert v_rep_explicit.valid_chunks_count == 2
    assert v_rep_explicit.rejected_chunks_count == 0


def test_replacement_lock_prevents_same_scope_race_and_releases_on_error() -> None:
    with acquire_replacement_lock("rel-2026-01", "doc-1"):
        with pytest.raises(Exception, match="Concurrent replacement already in progress"):
            with acquire_replacement_lock("rel-2026-01", "doc-1"):
                pass
        # Different scope is unaffected
        with acquire_replacement_lock("rel-2026-01", "doc-other"):
            pass

    # Error inside lock releases it cleanly
    with pytest.raises(RuntimeError):
        with acquire_replacement_lock("rel-2026-01", "doc-1"):
            raise RuntimeError("boom")
    assert ("rel-2026-01", "doc-1") not in _ACTIVE_REPLACEMENT_SCOPES


def test_java_registration_client_http_and_retry_after_qdrant_failure() -> None:
    settings = Settings(
        JAVA_BACKEND_URL="http://java-backend.test",
        INTERNAL_API_TOKEN="reg-secret",
        EMBEDDING_DIMENSION=64,
        QDRANT_COLLECTION_NAME="jura_option_a",
    )
    emb_service = EmbeddingService(settings=settings, model=_FakeEmbeddingModel(dim=64))
    c1 = _sample_chunk(chunk_id="opt-a-1", text="First option A chunk.")
    c2 = _sample_chunk(chunk_id="opt-a-2", text="Second option A chunk.")

    def make_client(handler):
        return JavaChunkRegistrationClient(settings, transport=httpx.MockTransport(handler))

    # 1. Registration failure (HTTP 500, timeout, connection error, release mismatch, partial response) prevents Qdrant upsert
    mock_qdrant = MagicMock(spec=QdrantVectorStoreService)
    mock_qdrant._settings = settings

    rep_500 = ingest_chunks_to_qdrant(
        [c1], emb_service, mock_qdrant,
        registration_client=make_client(lambda req: httpx.Response(500, json={"error": "db down"})),
    )
    assert rep_500.status == "FAILED"
    assert rep_500.upserted_count == 0
    mock_qdrant.upsert_points.assert_not_called()

    def raise_timeout(req):
        raise httpx.ReadTimeout("timeout", request=req)

    rep_to = ingest_chunks_to_qdrant(
        [c1], emb_service, mock_qdrant, registration_client=make_client(raise_timeout)
    )
    assert rep_to.status == "FAILED"
    mock_qdrant.upsert_points.assert_not_called()

    def raise_conn(req):
        raise httpx.ConnectError("refused", request=req)

    rep_conn = ingest_chunks_to_qdrant(
        [c1], emb_service, mock_qdrant, registration_client=make_client(raise_conn)
    )
    assert rep_conn.status == "FAILED"
    mock_qdrant.upsert_points.assert_not_called()

    # Release mismatch in Java response -> aborts Qdrant upsert
    rep_rel_mm = ingest_chunks_to_qdrant(
        [c1],
        emb_service,
        mock_qdrant,
        registration_client=make_client(
            lambda req: httpx.Response(
                200,
                json={
                    "corpusReleaseId": "WRONG-REL",
                    "registeredChunkIds": ["opt-a-1"],
                    "alreadyExistingChunkIds": [],
                    "rejectedChunks": [],
                    "allSucceeded": True,
                },
            )
        ),
    )
    assert rep_rel_mm.status == "FAILED"
    mock_qdrant.upsert_points.assert_not_called()

    # Partial registration / response ID mismatch -> aborts Qdrant upsert
    rep_partial_reg = ingest_chunks_to_qdrant(
        [c1, c2],
        emb_service,
        mock_qdrant,
        registration_client=make_client(
            lambda req: httpx.Response(
                200,
                json={
                    "corpusReleaseId": "rel-2026-01",
                    "registeredChunkIds": ["opt-a-1"],  # opt-a-2 missing!
                    "alreadyExistingChunkIds": [],
                    "rejectedChunks": [],
                    "allSucceeded": True,
                },
            )
        ),
    )
    assert rep_partial_reg.status == "FAILED"
    mock_qdrant.upsert_points.assert_not_called()

    # 2. Qdrant failure after successful PostgreSQL registration preserves PG & allows safe idempotent retry
    reg_client = _InMemoryRegistrationClient()
    failing_qdrant = MagicMock(spec=QdrantVectorStoreService)
    failing_qdrant._settings = settings
    failing_qdrant.upsert_points.side_effect = RuntimeError("Qdrant unavailable")

    rep_q_fail = ingest_chunks_to_qdrant(
        [c1, c2], emb_service, failing_qdrant, registration_client=reg_client
    )
    assert rep_q_fail.status == "FAILED"
    assert rep_q_fail.postgresql_registered_count == 2
    assert rep_q_fail.retry_vector_upsert_safe is True
    assert set(rep_q_fail.failed_vector_chunk_ids) == {"opt-a-1", "opt-a-2"}
    assert "opt-a-1" in reg_client.registered and "opt-a-2" in reg_client.registered

    # Retry against healthy Qdrant -> Java reports alreadyExistingChunkIds, Qdrant upserts & verifies!
    healthy_qdrant = QdrantVectorStoreService(settings=settings, client=QdrantClient(":memory:"))
    rep_retry = ingest_chunks_to_qdrant(
        [c1, c2], emb_service, healthy_qdrant, registration_client=reg_client
    )
    assert rep_retry.status == "SUCCESS"
    assert rep_retry.postgresql_registered_count == 0
    assert rep_retry.postgresql_already_existing_count == 2
    assert rep_retry.verified_count == 2
    assert rep_retry.verification_passed is True


def test_registration_response_strict_accounting_rejects_anomalies() -> None:
    settings = Settings(JAVA_BACKEND_URL="http://java-backend.test", EMBEDDING_DIMENSION=64)

    def make_client(body):
        return JavaChunkRegistrationClient(
            settings, transport=httpx.MockTransport(lambda req: httpx.Response(200, json=body))
        )

    c1 = _sample_chunk(chunk_id="c1", text="Chunk 1")
    c2 = _sample_chunk(chunk_id="c2", text="Chunk 2")
    items = [(c1, "p1"), (c2, "p2")]

    bad_bodies = [
        # Unexpected ID
        {"corpusReleaseId": "rel-2026-01", "registeredChunkIds": ["c1", "c2", "c-extra"], "alreadyExistingChunkIds": [], "rejectedChunks": [], "allSucceeded": True},
        # Overlapping ID in both lists
        {"corpusReleaseId": "rel-2026-01", "registeredChunkIds": ["c1", "c2"], "alreadyExistingChunkIds": ["c1"], "rejectedChunks": [], "allSucceeded": True},
        # Duplicate within registeredChunkIds
        {"corpusReleaseId": "rel-2026-01", "registeredChunkIds": ["c1", "c1", "c2"], "alreadyExistingChunkIds": [], "rejectedChunks": [], "allSucceeded": True},
        # Duplicate within alreadyExistingChunkIds
        {"corpusReleaseId": "rel-2026-01", "registeredChunkIds": ["c1"], "alreadyExistingChunkIds": ["c2", "c2"], "rejectedChunks": [], "allSucceeded": True},
        # Missing submitted ID
        {"corpusReleaseId": "rel-2026-01", "registeredChunkIds": ["c1"], "alreadyExistingChunkIds": [], "rejectedChunks": [], "allSucceeded": True},
        # Malformed response structure
        {"corpusReleaseId": "rel-2026-01", "registeredChunkIds": "c1", "alreadyExistingChunkIds": [], "rejectedChunks": [], "allSucceeded": True},
    ]

    for body in bad_bodies:
        with pytest.raises(JuraServiceError) as exc:
            make_client(body).register_chunks("rel-2026-01", items)
        assert exc.value.error_code in {"REGISTRATION_INCOMPLETE", "REGISTRATION_MALFORMED_RESPONSE"}
