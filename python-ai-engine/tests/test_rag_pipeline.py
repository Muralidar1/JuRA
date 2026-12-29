"""
tests/test_rag_pipeline.py

Phase 5 Basic RAG unit tests using mocked embedding, retrieval, and LLM services.
Covers:
- Query validation (empty, whitespace, max length)
- Semantic retrieval (top-K, min_score filtering, metadata preservation, text hydration)
- Context builder (provenance preservation, deduplication, token budget, overflow)
- LLM provider abstraction & configuration
- Grounded prompt construction & backend citation/claim validation
- Failure handling (no evidence, LLM timeout, invalid JSON/schema, provider error, context overflow)
- FastAPI POST /rag/query endpoint
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config.settings import Settings
from app.embeddings.embedding_service import EmbeddingService
from app.generation.llm_provider import GeminiLlmProvider, OpenAICompatibleLlmProvider, build_llm_provider
from app.main import create_app
from app.models.rag_contracts import BasicRagRequest, RetrievedChunkEvidence
from app.rag.prompt_builder import build_context_from_evidence, build_rag_prompts
from app.rag.rag_service import BasicRagService
from app.retrieval.retriever import (
    HydratedChunkRecord,
    HydrationResult,
    InMemoryChunkTextResolver,
    JavaChunkHydrationResolver,
    SemanticRetriever,
)
from app.utils.exceptions import ConfigurationError, DependencyUnavailableError, JuraServiceError
from app.validation.claim_validator import parse_and_validate_llm_output
from app.vectorstore.qdrant_service import VectorSearchResult
from scripts.sample_rag_queries import SAMPLE_QUERIES


class _FakeLlmProvider:
    provider_name = "mock-llm"
    model_name = "mock-model-v1"

    def __init__(self, response_text: str | Exception) -> None:
        self._response = response_text
        self.calls: list[tuple[str, str, float]] = []

    def generate_structured(
        self, system_prompt: str, user_prompt: str, timeout_seconds: float
    ) -> str:
        self.calls.append((system_prompt, user_prompt, timeout_seconds))
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


def _sample_evidence(chunk_id: str = "chunk-1", score: float = 0.85, text: str = "Section 34 jurisdiction is up to fifty lakh rupees.") -> RetrievedChunkEvidence:
    return RetrievedChunkEvidence(
        chunk_id=chunk_id,
        point_id=f"pt-{chunk_id}",
        score=score,
        instrument_id="inst-cpa-2019",
        provision_id="prov-sec-34",
        provision_version_id="ver-sec-34-1",
        document_id="doc-cpa-2019",
        corpus_release_id="rel-2026-01",
        section_number="Section 34",
        heading="Jurisdiction of District Commission",
        page_start=18,
        page_end=18,
        legal_status="IN_FORCE",
        text=text,
        text_resolved=True,
    )


def test_query_validation_enforces_non_empty_and_max_length() -> None:
    settings = Settings(MAX_QUERY_LENGTH=50)
    retriever = SemanticRetriever(settings, MagicMock(spec=EmbeddingService), MagicMock())

    assert retriever.validate_query("  What is Section 34?  ") == "What is Section 34?"

    with pytest.raises(JuraServiceError) as exc_empty:
        retriever.validate_query("   ")
    assert exc_empty.value.error_code == "INVALID_QUERY"

    with pytest.raises(JuraServiceError) as exc_long:
        retriever.validate_query("A" * 51)
    assert exc_long.value.error_code == "QUERY_TOO_LONG"

    # Pydantic model enforces max_length=2000 and mandatory corpus_release_id
    assert len(BasicRagRequest(query="A" * 2000, corpus_release_id="rel-1").query) == 2000
    with pytest.raises(ValidationError):
        BasicRagRequest(query="A" * 2001, corpus_release_id="rel-1")
    with pytest.raises(ValidationError):
        BasicRagRequest(query="Valid query", corpus_release_id="   ")

    with pytest.raises(JuraServiceError) as exc_rel:
        retriever.validate_corpus_release_id("  ")
    assert exc_rel.value.error_code == "INVALID_CORPUS_RELEASE_ID"


def test_semantic_retriever_filters_by_score_and_hydrates_text() -> None:
    settings = Settings(EMBEDDING_DIMENSION=4, RAG_TOP_K=3, RAG_MIN_SCORE=0.5)
    mock_emb = MagicMock(spec=EmbeddingService)
    mock_emb.embed_text.return_value = [0.5, 0.5, 0.5, 0.5]

    mock_qdrant = MagicMock()
    mock_qdrant.search.return_value = [
        VectorSearchResult(
            point_id="pt-1",
            score=0.82,
            payload={
                "chunk_id": "chunk-1",
                "instrument_id": "CPA_2019",
                "provision_id": "prov-34",
                "provision_version_id": "ver-34",
                "document_id": "doc-1",
                "corpus_release_id": "rel-1",
                "section_number": "Section 34",
                "page_start": 18,
                "page_end": 18,
                "legal_status": "IN_FORCE",
            },
        ),
        VectorSearchResult(
            point_id="pt-2",
            score=0.31,  # Below min_score=0.5
            payload={"chunk_id": "chunk-2"},
        ),
    ]

    resolver = InMemoryChunkTextResolver(
        {
            "chunk-1": HydratedChunkRecord(
                chunk_id="chunk-1",
                instrument_id="CPA_2019",
                provision_id="prov-34",
                provision_version_id="ver-34",
                document_id="doc-1",
                corpus_release_id="rel-1",
                section_number="Section 34",
                page_start=18,
                page_end=18,
                chunk_text="Authoritative text for Section 34.",
            )
        }
    )
    retriever = SemanticRetriever(settings, mock_emb, mock_qdrant, text_resolver=resolver)

    items, unhydrated, raw_count = retriever.retrieve(
        "District Commission jurisdiction", corpus_release_id="rel-1"
    )
    assert raw_count == 2
    assert unhydrated == []
    assert len(items) == 1
    assert items[0].chunk_id == "chunk-1"
    assert items[0].provision_id == "prov-34"
    assert items[0].page_start == 18
    assert items[0].text == "Authoritative text for Section 34."
    assert items[0].text_resolved is True
    # Mandatory corpus_release_id filter was passed to Qdrant
    assert mock_qdrant.search.call_args.kwargs["filters"]["corpus_release_id"] == "rel-1"


def test_context_builder_deduplicates_preserves_provenance_and_respects_budget() -> None:
    c1 = _sample_evidence(chunk_id="chunk-1", text="First chunk " * 20)
    c1_dup = _sample_evidence(chunk_id="chunk-1", text="Duplicate chunk")
    c2 = _sample_evidence(chunk_id="chunk-2", text="Second chunk " * 80)

    # Budget fits c1 but not c2
    built = build_context_from_evidence([c1, c1_dup, c2], token_budget=120)
    assert built.included_chunk_ids == ["chunk-1"]
    assert built.duplicate_skipped_ids == ["chunk-1"]
    assert built.excluded_for_budget_ids == ["chunk-2"]
    assert built.context_overflow is True
    assert "chunk_id=chunk-1" in built.context_text
    assert "source=doc-cpa-2019" in built.context_text
    assert "provision=prov-sec-34" in built.context_text
    assert "pages=18-18" in built.context_text

    sys_prompt, user_prompt = build_rag_prompts("What is Section 34?", built)
    assert "NOT provide legal advice" in sys_prompt
    assert "What is Section 34?" in user_prompt


def test_llm_provider_factory_configuration() -> None:
    with pytest.raises(ConfigurationError):
        build_llm_provider(Settings(LLM_PROVIDER="none"))

    gemini = build_llm_provider(Settings(LLM_PROVIDER="gemini", LLM_API_KEY="test-key"))
    assert isinstance(gemini, GeminiLlmProvider)

    openai = build_llm_provider(Settings(LLM_PROVIDER="openai", LLM_API_KEY="test-key"))
    assert isinstance(openai, OpenAICompatibleLlmProvider)
    assert openai.provider_name == "openai"

    ollama = build_llm_provider(Settings(LLM_PROVIDER="ollama"))
    assert isinstance(ollama, OpenAICompatibleLlmProvider)
    assert ollama.provider_name == "ollama"


def test_claim_validator_strips_hallucinated_citations() -> None:
    raw = json.dumps(
        {
            "answer_summary": "Section 34 sets District Commission jurisdiction.",
            "claims": [
                {
                    "statement": "District Commission hears claims up to 50 lakh.",
                    "evidence_ids": ["chunk-1", "hallucinated-999"],
                }
            ],
            "missing_information": [],
            "insufficient_evidence": False,
        }
    )
    validated = parse_and_validate_llm_output(raw, allowed_evidence_ids=["chunk-1"])
    assert validated.claims[0].evidence_ids == ["chunk-1"]
    assert validated.claims[0].unverified_evidence_ids == ["hallucinated-999"]
    assert validated.uncertainty.rejected_evidence_ids == ["hallucinated-999"]


def test_rag_service_end_to_end_and_failure_modes() -> None:
    settings = Settings(RAG_CONTEXT_TOKEN_BUDGET=3000)

    # 1. Happy path
    mock_retriever = MagicMock(spec=SemanticRetriever)
    mock_retriever.validate_query.side_effect = lambda q: q.strip()
    mock_retriever.validate_corpus_release_id.side_effect = lambda r: r.strip()
    mock_retriever.retrieve.return_value = ([_sample_evidence("chunk-1")], [], 1)

    llm_ok = _FakeLlmProvider(
        json.dumps(
            {
                "answer_summary": "Section 34 covers District Commission jurisdiction.",
                "claims": [{"statement": "Section 34 jurisdiction is up to fifty lakh rupees.", "evidence_ids": ["chunk-1"]}],
                "missing_information": [],
                "insufficient_evidence": False,
            }
        )
    )
    service = BasicRagService(settings, mock_retriever, llm_provider=llm_ok)
    res_ok = service.answer_question(
        BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-2026-01")
    )
    assert res_ok.status == "ANSWERED"
    assert res_ok.claims[0].evidence_ids == ["chunk-1"]
    assert "does not constitute legal advice" in res_ok.disclaimer

    # 2. No retrieved evidence -> INSUFFICIENT_EVIDENCE without calling LLM
    mock_retriever.retrieve.return_value = ([], [], 0)
    res_empty = service.answer_question(
        BasicRagRequest(query="Unknown topic?", corpus_release_id="rel-2026-01")
    )
    assert res_empty.status == "INSUFFICIENT_EVIDENCE"
    assert res_empty.uncertainty.insufficient_evidence is True
    assert len(llm_ok.calls) == 1  # Not called again

    # 3. LLM timeout -> FAILED
    mock_retriever.retrieve.return_value = ([_sample_evidence("chunk-1")], [], 1)
    timeout_service = BasicRagService(
        settings,
        mock_retriever,
        llm_provider=_FakeLlmProvider(JuraServiceError("timeout", status_code=504, error_code="LLM_TIMEOUT")),
    )
    res_timeout = timeout_service.answer_question(
        BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-2026-01")
    )
    assert res_timeout.status == "FAILED"
    assert "LLM_TIMEOUT" in res_timeout.answer_summary

    # 4. Invalid LLM JSON output -> FAILED
    bad_json_service = BasicRagService(
        settings,
        mock_retriever,
        llm_provider=_FakeLlmProvider("not valid json {{{"),
    )
    res_bad = bad_json_service.answer_question(
        BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-2026-01")
    )
    assert res_bad.status == "FAILED"
    assert "INVALID_LLM_OUTPUT" in res_bad.answer_summary

    # 5. Context overflow -> FAILED when even first chunk exceeds budget
    tiny_budget_service = BasicRagService(
        Settings(RAG_CONTEXT_TOKEN_BUDGET=5),
        mock_retriever,
        llm_provider=llm_ok,
    )
    res_overflow = tiny_budget_service.answer_question(
        BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-2026-01")
    )
    assert res_overflow.status == "FAILED"
    assert res_overflow.retrieval_metadata.context_overflow is True


def test_unhydrated_evidence_is_excluded_and_never_reaches_llm() -> None:
    settings = Settings(EMBEDDING_DIMENSION=4, RAG_CONTEXT_TOKEN_BUDGET=3000)
    mock_emb = MagicMock(spec=EmbeddingService)
    mock_emb.embed_text.return_value = [0.5, 0.5, 0.5, 0.5]
    mock_qdrant = MagicMock()
    mock_qdrant.search.return_value = [
        VectorSearchResult(
            point_id="pt-1",
            score=0.90,
            payload={
                "chunk_id": "chunk-1",
                "instrument_id": "inst-1",
                "provision_id": "prov-1",
                "provision_version_id": "ver-1",
                "document_id": "doc-1",
                "corpus_release_id": "rel-1",
                "section_number": "Section 34",
                "page_start": 18,
                "page_end": 18,
            },
        ),
        VectorSearchResult(
            point_id="pt-2",
            score=0.85,
            payload={
                "chunk_id": "chunk-2",
                "instrument_id": "inst-1",
                "provision_id": "prov-2",
                "provision_version_id": "ver-2",
                "document_id": "doc-1",
                "corpus_release_id": "rel-1",
                "section_number": "Section 35",
                "page_start": 19,
                "page_end": 19,
            },
        ),
    ]

    # 1. Partial hydration: chunk-1 resolved, chunk-2 missing
    resolver = InMemoryChunkTextResolver(
        {
            "chunk-1": HydratedChunkRecord(
                chunk_id="chunk-1",
                instrument_id="inst-1",
                provision_id="prov-1",
                provision_version_id="ver-1",
                document_id="doc-1",
                corpus_release_id="rel-1",
                section_number="Section 34",
                page_start=18,
                page_end=18,
                chunk_text="Hydrated text for chunk 1.",
            )
        }
    )
    retriever = SemanticRetriever(settings, mock_emb, mock_qdrant, text_resolver=resolver)
    llm_ok = _FakeLlmProvider(
        json.dumps(
            {
                "answer_summary": "Partial evidence answer.",
                "claims": [{"statement": "Claim from chunk 1.", "evidence_ids": ["chunk-1"]}],
                "missing_information": [],
                "insufficient_evidence": False,
            }
        )
    )
    rag = BasicRagService(settings, retriever, llm_provider=llm_ok)
    res_partial = rag.answer_question(
        BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-1")
    )
    assert res_partial.status == "PARTIAL_EVIDENCE"
    assert res_partial.retrieval_metadata.context_chunk_ids == ["chunk-1"]
    assert res_partial.retrieval_metadata.unhydrated_chunk_ids == ["chunk-2"]
    assert "chunk-2" not in llm_ok.calls[0][1]

    # 2. Complete hydration failure -> INSUFFICIENT_EVIDENCE without calling LLM
    empty_resolver = InMemoryChunkTextResolver({})
    retriever_none = SemanticRetriever(settings, mock_emb, mock_qdrant, text_resolver=empty_resolver)
    llm_never = _FakeLlmProvider("should not be called")
    res_none = BasicRagService(settings, retriever_none, llm_provider=llm_never).answer_question(
        BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-1")
    )
    assert res_none.status == "INSUFFICIENT_EVIDENCE"
    assert res_none.retrieval_metadata.unhydrated_chunk_ids == ["chunk-1", "chunk-2"]
    assert len(llm_never.calls) == 0

    # 3. Direct call to build_context_from_evidence refuses unhydrated chunk
    unhydrated_item = RetrievedChunkEvidence(
        chunk_id="chunk-bad", point_id="pt-bad", score=0.9, text="", text_resolved=False
    )
    with pytest.raises(ValueError):
        build_context_from_evidence([unhydrated_item], token_budget=1000)

    # 4. Provenance mismatch in hydration response excludes chunk
    class _MismatchedResolver:
        def resolve_chunks(self, chunk_ids, corpus_release_id):
            return HydrationResult(
                corpus_release_id=corpus_release_id,
                records_by_chunk_id={
                    "chunk-1": HydratedChunkRecord(
                        chunk_id="chunk-1",
                        instrument_id="inst-1",
                        provision_id="prov-1",
                        provision_version_id="WRONG-VER",
                        document_id="doc-1",
                        corpus_release_id=corpus_release_id,
                        section_number="Section 34",
                        page_start=18,
                        page_end=18,
                        chunk_text="Mismatched text",
                    )
                },
            )

    ret_mismatch = SemanticRetriever(settings, mock_emb, mock_qdrant, text_resolver=_MismatchedResolver())
    ev_m, unhyd_m, _ = ret_mismatch.retrieve("test", corpus_release_id="rel-1")
    assert ev_m == []
    assert "chunk-1" in unhyd_m


def test_strict_provenance_verification_all_required_and_nullable_fields() -> None:
    base_qdrant = {
        "chunk_id": "c1",
        "corpus_release_id": "rel-1",
        "document_id": "doc-1",
        "instrument_id": "inst-1",
        "provision_id": "prov-1",
        "provision_version_id": "ver-1",
        "section_number": "Section 34",
        "page_start": 10,
        "page_end": 11,
    }
    base_hydrated = HydratedChunkRecord(
        chunk_id="c1",
        corpus_release_id="rel-1",
        document_id="doc-1",
        instrument_id="inst-1",
        provision_id="prov-1",
        provision_version_id="ver-1",
        section_number="Section 34",
        page_start=10,
        page_end=11,
        chunk_text="Authoritative text.",
    )

    assert SemanticRetriever._provenance_matches("c1", base_qdrant, base_hydrated, "rel-1") is True

    # Nullable section_number allowed ONLY when both sides are None
    q_null_sec = dict(base_qdrant, section_number=None)
    h_null_sec = base_hydrated.model_copy(update={"section_number": None})
    assert SemanticRetriever._provenance_matches("c1", q_null_sec, h_null_sec, "rel-1") is True
    assert SemanticRetriever._provenance_matches("c1", q_null_sec, base_hydrated, "rel-1") is False

    # Each required field missing from Qdrant must reject
    for key in (
        "chunk_id",
        "corpus_release_id",
        "document_id",
        "instrument_id",
        "provision_id",
        "provision_version_id",
        "page_start",
        "page_end",
    ):
        bad_q = dict(base_qdrant)
        bad_q[key] = None
        assert SemanticRetriever._provenance_matches("c1", bad_q, base_hydrated, "rel-1") is False

    # Each required field missing from Java hydration must reject
    for key in (
        "corpus_release_id",
        "document_id",
        "instrument_id",
        "provision_id",
        "provision_version_id",
        "page_start",
        "page_end",
    ):
        bad_h = base_hydrated.model_copy(update={key: None})
        assert SemanticRetriever._provenance_matches("c1", base_qdrant, bad_h, "rel-1") is False

    # Specific mismatches
    assert SemanticRetriever._provenance_matches(
        "c1", base_qdrant, base_hydrated.model_copy(update={"section_number": "Section 35"}), "rel-1"
    ) is False
    assert SemanticRetriever._provenance_matches(
        "c1", base_qdrant, base_hydrated.model_copy(update={"page_start": 99}), "rel-1"
    ) is False
    assert SemanticRetriever._provenance_matches(
        "c1", base_qdrant, base_hydrated.model_copy(update={"page_end": 99}), "rel-1"
    ) is False
    assert SemanticRetriever._provenance_matches(
        "c1", base_qdrant, base_hydrated.model_copy(update={"corpus_release_id": "rel-other"}), "rel-1"
    ) is False


def test_java_chunk_hydration_resolver_http_scenarios() -> None:
    settings = Settings(
        JAVA_BACKEND_URL="http://java-backend.test",
        INTERNAL_API_TOKEN="secret-internal-token",
        REQUEST_TIMEOUT_SECONDS=2.0,
        EMBEDDING_DIMENSION=4,
    )

    def make_resolver(handler):
        return JavaChunkHydrationResolver(settings, transport=httpx.MockTransport(handler))

    # 1. HTTP 401, 403, 400, 422, 500 -> DependencyUnavailableError
    for status_code in (401, 403, 400, 422, 500):
        res = make_resolver(lambda req, sc=status_code: httpx.Response(sc, json={"error": "fail"}))
        with pytest.raises(DependencyUnavailableError):
            res.resolve_chunks(["c1"], "rel-1")

    # 2. Connection failure & Timeout -> DependencyUnavailableError
    def raise_connect(req):
        raise httpx.ConnectError("connection refused", request=req)

    with pytest.raises(DependencyUnavailableError):
        make_resolver(raise_connect).resolve_chunks(["c1"], "rel-1")

    def raise_timeout(req):
        raise httpx.ReadTimeout("timed out", request=req)

    with pytest.raises(DependencyUnavailableError):
        make_resolver(raise_timeout).resolve_chunks(["c1"], "rel-1")

    # 3. Invalid JSON & empty body -> DependencyUnavailableError
    with pytest.raises(DependencyUnavailableError):
        make_resolver(lambda req: httpx.Response(200, text="not-json")).resolve_chunks(["c1"], "rel-1")
    with pytest.raises(DependencyUnavailableError):
        make_resolver(lambda req: httpx.Response(200, text="")).resolve_chunks(["c1"], "rel-1")

    # 4. Corpus release mismatch -> JuraServiceError(HYDRATION_PROVENANCE_MISMATCH)
    res_rel_mismatch = make_resolver(
        lambda req: httpx.Response(
            200,
            json={"corpusReleaseId": "rel-WRONG", "chunks": [], "missingChunkIds": []},
        )
    )
    with pytest.raises(JuraServiceError) as exc_mm:
        res_rel_mismatch.resolve_chunks(["c1"], "rel-1")
    assert exc_mm.value.error_code == "HYDRATION_PROVENANCE_MISMATCH"

    # 5. Partial hydration + missing chunk IDs + X-Internal-Token verification
    captured_headers = {}

    def partial_handler(req: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(req.headers))
        return httpx.Response(
            200,
            json={
                "corpusReleaseId": "rel-1",
                "chunks": [
                    {
                        "chunkId": "c1",
                        "instrumentId": "inst-1",
                        "provisionId": "prov-1",
                        "provisionVersionId": "ver-1",
                        "sourceDocumentId": "doc-1",
                        "corpusReleaseId": "rel-1",
                        "sectionOrRule": "Section 34",
                        "pageStart": 10,
                        "pageEnd": 10,
                        "chunkText": "Authoritative Java text.",
                    }
                ],
                "missingChunkIds": ["c2"],
            },
        )

    hydration = make_resolver(partial_handler).resolve_chunks(["c1", "c2"], "rel-1")
    assert captured_headers.get("x-internal-token") == "secret-internal-token"
    assert list(hydration.records_by_chunk_id.keys()) == ["c1"]
    assert hydration.missing_chunk_ids == ["c2"]
    assert hydration.records_by_chunk_id["c1"].chunk_text == "Authoritative Java text."

    # 6. End-to-end: unverified/mismatched HTTP chunk never reaches LLM
    mock_emb = MagicMock(spec=EmbeddingService)
    mock_emb.embed_text.return_value = [0.5, 0.5, 0.5, 0.5]
    mock_qdrant = MagicMock()
    mock_qdrant.search.return_value = [
        VectorSearchResult(
            point_id="pt-1",
            score=0.95,
            payload={
                "chunk_id": "c1",
                "instrument_id": "inst-1",
                "provision_id": "prov-1",
                "provision_version_id": "WRONG-VER",
                "document_id": "doc-1",
                "corpus_release_id": "rel-1",
                "section_number": "Section 34",
                "page_start": 10,
                "page_end": 10,
            },
        )
    ]
    llm_never = _FakeLlmProvider("must not be called")
    rag = BasicRagService(
        settings,
        SemanticRetriever(settings, mock_emb, mock_qdrant, text_resolver=make_resolver(partial_handler)),
        llm_provider=llm_never,
    )
    rag_res = rag.answer_question(BasicRagRequest(query="What is Section 34?", corpus_release_id="rel-1"))
    assert rag_res.status == "INSUFFICIENT_EVIDENCE"
    assert len(llm_never.calls) == 0


def test_fastapi_rag_query_endpoint_and_sample_queries() -> None:
    assert len(SAMPLE_QUERIES) >= 3

    app = create_app(Settings(ENVIRONMENT="test", RAG_CONTEXT_TOKEN_BUDGET=3000))
    mock_retriever = MagicMock(spec=SemanticRetriever)
    mock_retriever.validate_query.side_effect = lambda q: q.strip()
    mock_retriever.validate_corpus_release_id.side_effect = lambda r: r.strip()
    mock_retriever.retrieve.return_value = (
        [_sample_evidence("chunk-1").model_copy(update={"corpus_release_id": SAMPLE_QUERIES[0].corpus_release_id})],
        [],
        1,
    )
    app.state.rag_service = BasicRagService(
        app.state.settings,
        mock_retriever,
        llm_provider=_FakeLlmProvider(
            json.dumps(
                {
                    "answer_summary": "Grounded answer.",
                    "claims": [{"statement": "Claim 1", "evidence_ids": ["chunk-1"]}],
                    "missing_information": [],
                    "insufficient_evidence": False,
                }
            )
        ),
    )

    with TestClient(app) as client:
        resp = client.post(
            "/rag/query",
            headers={"X-Correlation-ID": "corr-test-123"},
            json={
                "query_id": "q-test-123",
                "query": SAMPLE_QUERIES[0].query,
                "corpus_release_id": SAMPLE_QUERIES[0].corpus_release_id,
                "eligible_provision_version_ids": ["ver-sec-34-1"],
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("X-Correlation-ID") == "corr-test-123"
        data = resp.json()
        assert data["query_id"] == "q-test-123"
        assert data["status"] == "ANSWERED"
        assert data["claims"][0]["evidence_ids"] == ["chunk-1"]
        assert data["retrieval_metadata"]["context_chunk_ids"] == ["chunk-1"]

        # Empty eligible_provision_version_ids must abstain without querying Qdrant
        mock_emb = MagicMock(spec=EmbeddingService)
        mock_qdrant = MagicMock()
        strict_retriever = SemanticRetriever(
            app.state.settings,
            mock_emb,
            mock_qdrant,
            text_resolver=InMemoryChunkTextResolver({}),
        )
        ev, unhyd, raw_cnt = strict_retriever.retrieve(
            "Explain Section 1",
            corpus_release_id="rel-1",
            eligible_provision_version_ids=[],
        )
        assert ev == [] and unhyd == [] and raw_cnt == 0
        mock_qdrant.search.assert_not_called()

        # Blank query, missing corpus_release_id, and oversized query rejected (422)
        assert client.post("/rag/query", json={"query": "   ", "corpus_release_id": "rel-1"}).status_code == 422
        assert client.post("/rag/query", json={"query": "Valid question"}).status_code == 422
        assert (
            client.post(
                "/rag/query",
                json={"query": "A" * 2001, "corpus_release_id": "rel-1"},
            ).status_code
            == 422
        )


def _mp_worker_idemp(db_path_str: str, query_id: str, counter_file_str: str) -> None:
    """Top-level multiprocessing worker for cross-process idempotency verification."""
    import time as _t
    from pathlib import Path as _P
    from app.models.rag_contracts import BasicRagResponse
    from app.rag.idempotency import QueryIdempotencyStore, compute_request_fingerprint

    store = QueryIdempotencyStore(db_path=_P(db_path_str), ttl_seconds=60, max_entries=100, lease_seconds=10.0)
    req = BasicRagRequest(query_id=query_id, query="Cross-process query?", corpus_release_id="rel-1")
    fp = compute_request_fingerprint(req)
    cached, owner_token = store.acquire_or_wait(query_id, fp, wait_timeout_seconds=10.0)
    if cached is not None or owner_token is None:
        return
    # Record that this process executed the "LLM"
    with open(counter_file_str, "a", encoding="utf-8") as fh:
        fh.write("1\n")
    _t.sleep(0.15)
    resp = BasicRagResponse(
        query_id=query_id,
        query="Cross-process query?",
        status="ANSWERED",
        answer_summary="Cross-process answer.",
        retrieval_metadata={"top_k": 5, "min_score": 0.25, "corpus_release_id": "rel-1"},
    )
    store.complete(query_id, fp, owner_token, resp)


def test_python_query_idempotency_multiprocess_restart_expiry_and_storage_failure(tmp_path) -> None:
    import concurrent.futures
    import multiprocessing as mp
    import sqlite3
    import time as _time
    from app.models.rag_contracts import BasicRagResponse
    from app.rag.idempotency import (
        IdempotencyConflictError,
        QueryIdempotencyStore,
        compute_request_fingerprint,
    )
    from app.utils.exceptions import DependencyUnavailableError

    db_path = tmp_path / "idemp_mp.sqlite3"
    settings = Settings(ENVIRONMENT="test", RAG_CONTEXT_TOKEN_BUDGET=3000)
    mock_retriever = MagicMock(spec=SemanticRetriever)
    mock_retriever.validate_query.side_effect = lambda q: q.strip()
    mock_retriever.validate_corpus_release_id.side_effect = lambda r: r.strip()
    mock_retriever.retrieve.return_value = ([_sample_evidence("chunk-1")], [], 1)

    call_count = {"n": 0}

    class _CountingLlm:
        provider_name = "mock-llm"
        model_name = "mock-v1"

        def generate_structured(self, system_prompt: str, user_prompt: str, timeout_seconds: float) -> str:
            call_count["n"] += 1
            _time.sleep(0.05)
            return json.dumps({
                "status": "ANSWERED",
                "answer_summary": "Grounded answer.",
                "claims": [{"statement": "Claim 1", "evidence_ids": ["chunk-1"]}],
                "missing_information": [],
                "insufficient_evidence": False,
            })

    # 1. Thread concurrency + sequential + restart after completed response
    store1 = QueryIdempotencyStore(db_path=db_path, ttl_seconds=60, max_entries=2)
    service1 = BasicRagService(settings, mock_retriever, llm_provider=_CountingLlm(), idempotency_store=store1)
    req = BasicRagRequest(query_id="q-idemp-1", query="What is Section 1?", corpus_release_id="rel-2026-01")

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = pool.submit(service1.answer_question, req).result(), pool.submit(service1.answer_question, req).result()
    assert call_count["n"] == 1
    assert r1.status == "ANSWERED" and r2.status == "ANSWERED"

    # Simulated restart: new QueryIdempotencyStore instance pointing at same SQLite DB
    store_restarted = QueryIdempotencyStore(db_path=db_path, ttl_seconds=60, max_entries=2)
    service_restarted = BasicRagService(settings, mock_retriever, llm_provider=_CountingLlm(), idempotency_store=store_restarted)
    r3 = service_restarted.answer_question(req)
    assert call_count["n"] == 1
    assert r3.answer_summary == r1.answer_summary

    # Mismatched fingerprint -> 409
    with pytest.raises(IdempotencyConflictError):
        service_restarted.answer_question(
            BasicRagRequest(query_id="q-idemp-1", query="Different question?", corpus_release_id="rel-1")
        )

    # 2. Separate-process concurrency: 2 OS processes race on the same query_id -> only 1 executes
    mp_db = tmp_path / "mp_race.sqlite3"
    counter_file = tmp_path / "mp_calls.txt"
    ctx = mp.get_context("spawn")
    p1 = ctx.Process(target=_mp_worker_idemp, args=(str(mp_db), "q-mp-1", str(counter_file)))
    p2 = ctx.Process(target=_mp_worker_idemp, args=(str(mp_db), "q-mp-1", str(counter_file)))
    p1.start()
    p2.start()
    p1.join(timeout=15)
    p2.join(timeout=15)
    assert p1.exitcode == 0 and p2.exitcode == 0
    assert len(counter_file.read_text(encoding="utf-8").splitlines()) == 1

    # 3. Stale IN_PROGRESS recovery after worker crash/restart
    crash_db = tmp_path / "crash.sqlite3"
    crash_store = QueryIdempotencyStore(db_path=crash_db, ttl_seconds=60, max_entries=10, lease_seconds=1.0)
    crash_req = BasicRagRequest(query_id="q-crash-1", query="Crash test?", corpus_release_id="rel-1")
    fp_crash = compute_request_fingerprint(crash_req)
    cached, tok = crash_store.acquire_or_wait("q-crash-1", fp_crash, wait_timeout_seconds=1.0)
    assert cached is None and tok is not None
    # Simulate expired lease (worker died before complete/abort)
    with sqlite3.connect(str(crash_db)) as conn:
        conn.execute("UPDATE rag_idempotency SET expires_at = ? WHERE query_id = ?", (0.0, "q-crash-1"))
        conn.commit()
    recovered_store = QueryIdempotencyStore(db_path=crash_db, ttl_seconds=60, max_entries=10, lease_seconds=5.0)
    cached2, tok2 = recovered_store.acquire_or_wait("q-crash-1", fp_crash, wait_timeout_seconds=2.0)
    assert cached2 is None and tok2 is not None and tok2 != tok

    # 4. TTL expiration
    ttl_db = tmp_path / "ttl.sqlite3"
    ttl_store = QueryIdempotencyStore(db_path=ttl_db, ttl_seconds=1, max_entries=10)
    ttl_req = BasicRagRequest(query_id="q-ttl-1", query="TTL test?", corpus_release_id="rel-1")
    ttl_fp = compute_request_fingerprint(ttl_req)
    _, ttl_tok = ttl_store.acquire_or_wait("q-ttl-1", ttl_fp)
    ttl_store.complete("q-ttl-1", ttl_fp, ttl_tok, BasicRagResponse(query="TTL test?", status="ANSWERED", answer_summary="ok", retrieval_metadata={"top_k": 5, "min_score": 0.0}))
    _time.sleep(1.1)
    _, ttl_tok2 = ttl_store.acquire_or_wait("q-ttl-1", ttl_fp)
    assert ttl_tok2 is not None

    # 5. Storage failure -> DependencyUnavailableError (503)
    bad_path = tmp_path / "not_a_dir"
    bad_path.write_text("corrupt", encoding="utf-8")
    with pytest.raises(DependencyUnavailableError):
        QueryIdempotencyStore(db_path=bad_path / "db.sqlite3")


def test_extended_terminal_statuses_conflict_and_withheld_blocking() -> None:
    # 1. NEEDS_FACTS & OUT_OF_SCOPE
    for st in ("NEEDS_FACTS", "OUT_OF_SCOPE"):
        res = parse_and_validate_llm_output(
            json.dumps({"status": st, "status_reason": f"Reason for {st}", "answer_summary": "Summary", "claims": []}),
            allowed_evidence_ids=["c-1"],
        )
        assert res.status == st

    # 2. Genuine incompatible claims with valid evidence -> CONFLICT
    conflict_ok = parse_and_validate_llm_output(
        json.dumps({
            "status": "CONFLICT",
            "status_reason": "Incompatible statutory mandates.",
            "answer_summary": "Conflict found.",
            "claims": [
                {"statement": "Clause A mandates X", "evidence_ids": ["c-1"]},
                {"statement": "Clause B prohibits X", "evidence_ids": ["c-2"]},
            ],
            "conflicts": [{
                "claim_a": "Clause A mandates X",
                "evidence_ids_a": ["c-1"],
                "claim_b": "Clause B prohibits X",
                "evidence_ids_b": ["c-2"],
                "conflict_type": "DIRECT_CONTRADICTION",
                "same_legal_context": True,
                "conflict_reason": "Direct contradiction on identical subject.",
            }],
        }),
        allowed_evidence_ids=["c-1", "c-2"],
    )
    assert conflict_ok.status == "CONFLICT"
    assert len(conflict_ok.uncertainty.conflicts) == 1

    # 3. Two chunks agreeing -> ANSWERED (not CONFLICT)
    agreeing = parse_and_validate_llm_output(
        json.dumps({
            "status": "ANSWERED",
            "answer_summary": "Both chunks agree.",
            "claims": [{"statement": "Unified rule", "evidence_ids": ["c-1", "c-2"]}],
        }),
        allowed_evidence_ids=["c-1", "c-2"],
    )
    assert agreeing.status == "ANSWERED"

    # 4. Different conditions / legal versions (same_legal_context=False) -> NOT CONFLICT
    diff_ctx = parse_and_validate_llm_output(
        json.dumps({
            "status": "CONFLICT",
            "answer_summary": "Different conditions.",
            "claims": [{"statement": "Rule A", "evidence_ids": ["c-1"]}],
            "conflicts": [{
                "claim_a": "Rule under 2019 Act",
                "evidence_ids_a": ["c-1"],
                "claim_b": "Rule under 1986 Act",
                "evidence_ids_b": ["c-2"],
                "conflict_type": "INCOMPATIBLE_OUTCOME",
                "same_legal_context": False,
                "conflict_reason": "Different historical versions.",
            }],
        }),
        allowed_evidence_ids=["c-1", "c-2"],
    )
    assert diff_ctx.status != "CONFLICT"

    # 5. Unsupported conflict (empty conflicts or hallucinated evidence) -> rejected/downgraded
    hallucinated_conflict = parse_and_validate_llm_output(
        json.dumps({
            "status": "CONFLICT",
            "answer_summary": "Fake conflict.",
            "claims": [],
            "conflicts": [{
                "claim_a": "A",
                "evidence_ids_a": ["c-1"],
                "claim_b": "B",
                "evidence_ids_b": ["hallucinated-99"],
                "conflict_type": "DIRECT_CONTRADICTION",
                "same_legal_context": True,
                "conflict_reason": "Fake",
            }],
        }),
        allowed_evidence_ids=["c-1", "c-2"],
    )
    assert hallucinated_conflict.status == "INSUFFICIENT_EVIDENCE"

    # 6. 100% hallucinated citations -> INSUFFICIENT_EVIDENCE (NOT ANSWER_WITHHELD)
    all_hallucinated = parse_and_validate_llm_output(
        json.dumps({
            "status": "ANSWERED",
            "answer_summary": "Ungrounded.",
            "claims": [{"statement": "Fake claim", "evidence_ids": ["fake-99"]}],
        }),
        allowed_evidence_ids=["c-1"],
    )
    assert all_hallucinated.status != "ANSWER_WITHHELD"
    assert all_hallucinated.uncertainty.insufficient_evidence is True
    assert all_hallucinated.uncertainty.rejected_evidence_ids == ["fake-99"]

    # 7. LLM attempting ANSWER_WITHHELD (blocked without approved policy) -> INVALID_LLM_OUTPUT
    with pytest.raises(JuraServiceError) as withheld_exc:
        parse_and_validate_llm_output(
            json.dumps({"status": "ANSWER_WITHHELD", "answer_summary": "Withheld", "claims": []}),
            allowed_evidence_ids=["c-1"],
        )
    assert withheld_exc.value.error_code == "INVALID_LLM_OUTPUT"

    # 8. Arbitrary invalid status string rejected
    with pytest.raises(JuraServiceError) as exc_info:
        parse_and_validate_llm_output(
            json.dumps({"status": "INVENTED_STATUS", "answer_summary": "Bad", "claims": []}),
            allowed_evidence_ids=["c-1"],
        )
    assert exc_info.value.error_code == "INVALID_LLM_OUTPUT"
