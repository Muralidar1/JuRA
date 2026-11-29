"""
tests/test_qdrant_integration.py

Phase 4 integration tests against an isolated local Qdrant instance.
Excluded from default unit test runs via pyproject.toml (`addopts = "-m 'not integration'"`).

Safe test setup:
  1. Start an isolated test Qdrant container on a dedicated port (e.g. 6335):
       docker run -d --name jura-qdrant-test -p 6335:6333 qdrant/qdrant
  2. Set JURA_TEST_QDRANT_URL explicitly (must NOT match production QDRANT_URL):
       $env:JURA_TEST_QDRANT_URL="http://localhost:6335"
  3. Run explicitly:
       python -m pytest tests/ -m integration -v --tb=short
"""

from __future__ import annotations

import os
import uuid

import numpy as np
import pytest

from app.chunking.legal_chunker import LegalChunk
from app.config.settings import Settings
from app.embeddings.embedding_service import EmbeddingService
from app.ingestion.chunk_registration_client import ChunkRegistrationBatchResult
from app.ingestion.vector_ingestion_service import ingest_chunks_to_qdrant
from app.utils.exceptions import ConfigurationError
from app.vectorstore.qdrant_service import QdrantVectorStoreService, compute_qdrant_point_id


class _DeterministicIntegrationModel:
    """Offline deterministic 64-d encoder so Qdrant integration tests do not require HF network."""

    def get_sentence_embedding_dimension(self) -> int:
        return 64

    def encode(
        self,
        texts: list[str],
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
    ) -> np.ndarray:
        rows = []
        for idx, text in enumerate(texts):
            vec = np.zeros(64, dtype=np.float32)
            vec[0] = float(len(text))
            vec[1] = float(idx + 1)
            norm = float(np.linalg.norm(vec))
            if normalize_embeddings and norm > 0:
                vec = vec / norm
            rows.append(vec)
        return np.asarray(rows, dtype=np.float32)


@pytest.mark.integration
def test_qdrant_live_collection_upsert_search_filter_and_mismatch() -> None:
    qdrant_url = os.getenv("JURA_TEST_QDRANT_URL", "").strip()
    if not qdrant_url:
        pytest.skip(
            "JURA_TEST_QDRANT_URL is not set; refusing to default to an arbitrary localhost:6333 Qdrant instance"
        )

    prod_qdrant_url = os.getenv("QDRANT_URL", "").strip()
    if prod_qdrant_url and qdrant_url.rstrip("/") == prod_qdrant_url.rstrip("/"):
        pytest.fail("JURA_TEST_QDRANT_URL must not match production QDRANT_URL")

    collection_name = f"jura_it_{uuid.uuid4().hex[:8]}"

    settings = Settings(
        QDRANT_URL=qdrant_url,
        QDRANT_COLLECTION_NAME=collection_name,
        QDRANT_DISTANCE_METRIC="Cosine",
        EMBEDDING_DIMENSION=64,
    )
    qdrant_service = QdrantVectorStoreService(settings=settings)
    if not qdrant_service.health_check():
        pytest.skip(f"Isolated test Qdrant not reachable at {qdrant_url}")

    emb_service = EmbeddingService(settings=settings, model=_DeterministicIntegrationModel())

    chunk_a = LegalChunk(
        chunk_id="it-chunk-a",
        instrument_id="inst-cpa-2019",
        provision_id="prov-2",
        provision_version_id="ver-2",
        source_document_id="doc-2",
        corpus_release_id="rel-it",
        corpus_release_tag="it",
        unit_type="SECTION",
        section_or_rule="Section 2",
        page_start=1,
        page_end=1,
        legal_status="IN_FORCE",
        chunk_index=0,
        total_chunks_in_unit=1,
        text="Consumer definition under Consumer Protection Act 2019.",
    )
    chunk_b = LegalChunk(
        chunk_id="it-chunk-b",
        instrument_id="inst-cpa-1986",
        provision_id="prov-old",
        provision_version_id="ver-old",
        source_document_id="doc-old",
        corpus_release_id="rel-it",
        corpus_release_tag="it",
        unit_type="SECTION",
        section_or_rule="Section 11",
        page_start=4,
        page_end=4,
        legal_status="REPEALED",
        chunk_index=0,
        total_chunks_in_unit=1,
        text="Jurisdiction of the District Forum under the 1986 Act.",
    )

    class _StubRegistrationClient:
        def register_chunks(self, corpus_release_id, chunks_with_point_ids, batch_size=32):
            return ChunkRegistrationBatchResult(
                corpus_release_id=corpus_release_id,
                registered_chunk_ids=[c.chunk_id for c, _ in chunks_with_point_ids],
                all_succeeded=True,
            )

    reg_client = _StubRegistrationClient()

    try:
        report1 = ingest_chunks_to_qdrant(
            [chunk_a, chunk_b], emb_service, qdrant_service, registration_client=reg_client
        )
        assert report1.status == "SUCCESS"
        assert report1.verification_passed
        assert report1.verified_count == 2

        # Re-upsert should not duplicate points
        report2 = ingest_chunks_to_qdrant(
            [chunk_a, chunk_b], emb_service, qdrant_service, registration_client=reg_client
        )
        assert report2.verified_count == 2

        # Point retrieval
        pid_a = compute_qdrant_point_id("it-chunk-a")
        fetched = qdrant_service.get_points_by_ids([pid_a])
        assert len(fetched) == 1
        assert fetched[0]["payload"]["chunk_id"] == "it-chunk-a"

        # Search + payload filtering
        qvec = emb_service.embed_text("Consumer Protection Act 2019")
        hits = qdrant_service.search(qvec, limit=5, filters={"legal_status": "IN_FORCE"})
        assert len(hits) == 1
        assert hits[0].payload["chunk_id"] == "it-chunk-a"

        # Mismatched dimension must raise ConfigurationError
        bad_settings = Settings(
            QDRANT_URL=qdrant_url,
            QDRANT_COLLECTION_NAME=collection_name,
            QDRANT_DISTANCE_METRIC="Cosine",
            EMBEDDING_DIMENSION=128,
        )
        bad_service = QdrantVectorStoreService(settings=bad_settings)
        with pytest.raises(ConfigurationError):
            bad_service.ensure_collection()
    finally:
        qdrant_service._get_client().delete_collection(collection_name=collection_name)
