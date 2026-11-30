"""
tests/test_phase8_hybrid_retrieval.py

Phase 8 Unit, Hybrid RRF, Relation Expansion, and Evaluation Benchmark Tests.
"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.config.settings import Settings
from app.models.rag_contracts import BasicRagRequest
from app.retrieval.fulltext_client import (
    FullTextHit,
    InMemoryFullTextSearchClient,
    JavaFullTextSearchClient,
)
from app.retrieval.hybrid_retriever import HybridRetriever, reciprocal_rank_fusion
from app.retrieval.legal_identifier import extract_legal_identifiers, match_chunk_identifiers
from app.retrieval.relation_client import (
    InMemoryRelationExpansionClient,
    InspectedRelation,
    JavaRelationExpansionClient,
    LinkedChunkRecord,
)
from app.retrieval.retriever import HydratedChunkRecord, InMemoryChunkTextResolver, SemanticRetriever
from app.utils.exceptions import DependencyUnavailableError


REL_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
INST_ID = "11111111-1111-4111-8111-111111111001"
DOC_ID = "22222222-2222-4222-8222-222222222001"
VER_ELIGIBLE_1 = "44444444-4444-4444-8444-444444444001"
VER_ELIGIBLE_2 = "44444444-4444-4444-8444-444444444002"
VER_INELIGIBLE = "44444444-4444-4444-8444-444444444999"


class _StubEmbeddingService:
    def embed_text(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


class _StubQdrantService:
    def __init__(self, hits_by_query: dict[str, list[Any]] | None = None, fail: bool = False) -> None:
        self._hits = hits_by_query or {}
        self._fail = fail
        self.last_query: str = ""

    def search(self, query_vector: list[float], limit: int, filters: dict[str, Any], collection_name: str | None = None) -> list[Any]:
        if self._fail:
            raise DependencyUnavailableError("Qdrant simulated failure")
        eligible = set(filters.get("provision_version_id") or [])
        all_hits = self._hits.get(self.last_query, [])
        if eligible:
            return [h for h in all_hits if h.payload.get("provision_version_id") in eligible][:limit]
        return all_hits[:limit]


def _make_record(cid: str, prov_id: str, ver_id: str, sec: str, heading: str, text: str) -> HydratedChunkRecord:
    return HydratedChunkRecord(
        chunk_id=cid,
        instrument_id=INST_ID,
        provision_id=prov_id,
        provision_version_id=ver_id,
        document_id=DOC_ID,
        corpus_release_id=REL_ID,
        section_number=sec,
        heading=heading,
        page_start=1,
        page_end=1,
        chunk_text=text,
    )


def _make_hit(cid: str, prov_id: str, ver_id: str, sec: str, score: float) -> Any:
    return SimpleNamespace(
        point_id=f"pt-{cid}",
        score=score,
        payload={
            "chunk_id": cid,
            "instrument_id": INST_ID,
            "provision_id": prov_id,
            "provision_version_id": ver_id,
            "document_id": DOC_ID,
            "corpus_release_id": REL_ID,
            "section_number": sec,
            "page_start": 1,
            "page_end": 1,
        },
    )


def test_exact_legal_identifier_normalization_and_no_prefix_confusion() -> None:
    idents = extract_legal_identifiers("Explain Section 2(1)(a), Rule 5(2), Article 21, and First Schedule for 50 lakh in 2020.")
    canonicals = [i.canonical for i in idents]
    assert canonicals == ["SECTION:2(1)(a)", "RULE:5(2)", "ARTICLE:21", "SCHEDULE:1"]

    # Section 2 must match Section 2, NOT Section 20
    sec2_idents = extract_legal_identifiers("What does Section 2 say?")
    assert match_chunk_identifiers(sec2_idents, section_number="2", unit_type="SECTION").matched is True
    assert match_chunk_identifiers(sec2_idents, section_number="20", unit_type="SECTION").matched is False

    # Rule 5 must match Rule 5, NOT Rule 15
    rule5_idents = extract_legal_identifiers("Check Rule 5")
    assert match_chunk_identifiers(rule5_idents, section_number="5", unit_type="RULE").matched is True
    assert match_chunk_identifiers(rule5_idents, section_number="15", unit_type="RULE").matched is False

    # Article 21 & whitespace variations
    art_idents = extract_legal_identifiers("Read Art.  21 and Sec. 17")
    assert [i.canonical for i in art_idents] == ["SECTION:17", "ARTICLE:21"]
    assert match_chunk_identifiers(art_idents, section_number="21", unit_type="ARTICLE").matched is True
    assert match_chunk_identifiers(art_idents, section_number="999", unit_type="SECTION").matched is False


def test_semantic_only_baseline_preserved_and_safe_defaults() -> None:
    default_settings = Settings(ENVIRONMENT="test")
    assert default_settings.HYBRID_RETRIEVAL_ENABLED is False
    assert default_settings.RELATION_EXPANSION_ENABLED is False

    # Even if RELATION_EXPANSION_ENABLED=True, semantic_only mode must never invoke HybridRetriever
    settings = Settings(ENVIRONMENT="test", HYBRID_RETRIEVAL_ENABLED=False, RELATION_EXPANSION_ENABLED=True, RAG_MIN_SCORE=-1.0)
    qdrant = _StubQdrantService(hits_by_query={"What is Section 2?": [
        _make_hit("c1", "p1", VER_ELIGIBLE_1, "2", 0.9),
        _make_hit("c2", "p2", VER_ELIGIBLE_1, "3", 0.8),
    ]})
    qdrant.last_query = "What is Section 2?"
    resolver = InMemoryChunkTextResolver({
        "c1": _make_record("c1", "p1", VER_ELIGIBLE_1, "2", "Def", "Text 1"),
        "c2": _make_record("c2", "p2", VER_ELIGIBLE_1, "3", "Other", "Text 2"),
    })
    sem_ret = SemanticRetriever(settings, _StubEmbeddingService(), qdrant, resolver)

    class _FailIfCalledHybrid:
        def retrieve_hybrid(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("HybridRetriever must not be invoked in semantic-only mode")

    class _StubLlm:
        provider_name = "stub"
        model_name = "stub-model"
        def generate_structured(self, system_prompt: str, user_prompt: str, timeout_seconds: float) -> str:
            return json.dumps({"status": "ANSWERED", "answer_summary": "Ok", "claims": [{"statement": "S", "evidence_ids": ["c1"]}]})

    from app.rag.rag_service import BasicRagService
    rag = BasicRagService(settings, sem_ret, llm_provider=_StubLlm(), hybrid_retriever=_FailIfCalledHybrid())  # type: ignore[arg-type]
    resp = rag.answer_question(BasicRagRequest(query="What is Section 2?", corpus_release_id=REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1]))
    assert resp.status == "ANSWERED"
    assert [e.chunk_id for e in resp.evidence] == ["c1", "c2"]
    assert resp.retrieval_metadata.retrieval_mode == "semantic_only"


def test_rrf_fusion_deduplication_tie_breaking_and_validation() -> None:
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([], [], rrf_k=0)

    ev_a = _make_hit("cA", "p1", VER_ELIGIBLE_1, "2", 0.9)
    ev_b = _make_hit("cB", "p2", VER_ELIGIBLE_1, "34", 0.8)
    from app.models.rag_contracts import RetrievedChunkEvidence

    sem = [
        RetrievedChunkEvidence(chunk_id="cA", point_id="pA", score=0.9, text="A", text_resolved=True),
        RetrievedChunkEvidence(chunk_id="cB", point_id="pB", score=0.8, text="B", text_resolved=True),
    ]
    fts = [
        FullTextHit(chunk_id="cB", rank=1, score=0.7),
        FullTextHit(chunk_id="cC", rank=2, score=0.5),
    ]

    fused = reciprocal_rank_fusion(sem, fts, rrf_k=60)
    # cB appears in both (sem rank 2 + fts rank 1) -> highest RRF score
    assert fused[0]["chunk_id"] == "cB"
    assert fused[0]["retrieval_origins"] == ["semantic", "fulltext"]
    assert fused[0]["semantic_rank"] == 2
    assert fused[0]["semantic_score"] == 0.8
    assert fused[0]["full_text_rank"] == 1
    assert fused[0]["full_text_score"] == 0.7
    assert math.isclose(fused[0]["rrf_score"], (1.0 / 62) + (1.0 / 61))

    # cA (sem rank 1) vs cC (fts rank 2) -> cA wins on higher RRF score
    assert [f["chunk_id"] for f in fused] == ["cB", "cA", "cC"]

    # Repeated chunk within the same source list must not be double-counted
    sem_dup = [
        RetrievedChunkEvidence(chunk_id="cA", point_id="pA", score=0.9, text="A", text_resolved=True),
        RetrievedChunkEvidence(chunk_id="cA", point_id="pA", score=0.85, text="A", text_resolved=True),
        RetrievedChunkEvidence(chunk_id="cB", point_id="pB", score=0.8, text="B", text_resolved=True),
    ]
    fused_dup = reciprocal_rank_fusion(sem_dup, [], rrf_k=60)
    assert len(fused_dup) == 2
    assert math.isclose(fused_dup[0]["rrf_score"], 1.0 / 61)
    assert fused_dup[1]["semantic_rank"] == 2


def test_hybrid_retriever_empty_eligible_abstains_and_records_partial_failures() -> None:
    settings = Settings(ENVIRONMENT="test", HYBRID_RETRIEVAL_ENABLED=True, RRF_K=60, MAX_RELATION_EXPANSIONS=2)
    qdrant = _StubQdrantService(fail=True)
    resolver = InMemoryChunkTextResolver({"c1": _make_record("c1", "p1", VER_ELIGIBLE_1, "34", "Jurisdiction", "Text 1")})
    sem_ret = SemanticRetriever(settings, _StubEmbeddingService(), qdrant, resolver)
    fts = InMemoryFullTextSearchClient({"query": [FullTextHit(chunk_id="c1", provision_id="p1", provision_version_id=VER_ELIGIBLE_1, rank=1, score=0.8)]})
    rel = InMemoryRelationExpansionClient()
    hybrid = HybridRetriever(settings, sem_ret, fts, rel)

    # Empty eligible list abstains cleanly
    ev_empty, _, _, _, trace_empty = hybrid.retrieve_hybrid("query", REL_ID, eligible_provision_version_ids=[])
    assert ev_empty == []
    assert trace_empty["abstained"] is True

    # Qdrant fails, PostgreSQL succeeds -> partial_failures recorded explicitly
    ev, _, _, partial_failures, trace = hybrid.retrieve_hybrid("query", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1])
    assert len(ev) == 1
    assert any("semantic_retrieval_failed" in f for f in partial_failures)
    assert trace["partial_failures"] == partial_failures

    # Both fail -> DependencyUnavailableError
    fts_failing = JavaFullTextSearchClient(
        settings,
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="down")),
    )
    hybrid_both_fail = HybridRetriever(settings, sem_ret, fts_failing, rel)
    with pytest.raises(DependencyUnavailableError):
        hybrid_both_fail.retrieve_hybrid("query", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1])


def test_java_fts_and_relation_http_clients() -> None:
    settings = Settings(ENVIRONMENT="test", JAVA_BACKEND_URL="http://java.test", INTERNAL_API_TOKEN="tok")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Internal-Token") == "tok"
        if request.url.path == "/api/internal/chunks/search":
            return httpx.Response(200, json={
                "corpus_release_id": REL_ID,
                "search_config": "english",
                "total_hits": 1,
                "results": [{"chunk_id": "c1", "provision_version_id": VER_ELIGIBLE_1, "rank": 1, "score": 0.65}],
            })
        if request.url.path == "/api/internal/chunks/relations/expand":
            return httpx.Response(200, json={
                "corpus_release_id": REL_ID,
                "inspected_relations": [{
                    "relation_id": "rel-1", "relation_type": "REFERS_TO",
                    "source_provision_id": "p1", "target_provision_id": "p2",
                    "verification_status": "VERIFIED", "included": True,
                }],
                "linked_chunks": [{
                    "chunk_id": "c2", "provision_id": "p2", "provision_version_id": VER_ELIGIBLE_1,
                    "corpus_release_id": REL_ID, "relation_id": "rel-1", "relation_type": "REFERS_TO",
                    "source_provision_id": "p1", "target_provision_id": "p2",
                    "expansion_depth": 1, "reason": "1-hop verified REFERS_TO",
                }],
            })
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    fts = JavaFullTextSearchClient(settings, transport=transport)
    fts_res = fts.search_chunks("Section 2", REL_ID, [VER_ELIGIBLE_1], limit=5)
    assert len(fts_res.results) == 1
    assert fts_res.results[0].chunk_id == "c1"

    rel = JavaRelationExpansionClient(settings, transport=transport)
    rel_res = rel.expand_relations(REL_ID, [VER_ELIGIBLE_1], ["p1"], max_expansions=3)
    assert len(rel_res.linked_chunks) == 1
    assert rel_res.linked_chunks[0].relation_type == "REFERS_TO"


def test_phase8_evaluation_benchmark_across_all_four_modes() -> None:
    """
    Section 10 Evaluation Benchmark (10 fixed queries across 4 retrieval modes):
      1. semantic_only
      2. fulltext_only
      3. hybrid_rrf
      4. hybrid_rrf_plus_relations
    Computes Recall@3, Precision@3, MRR, and nDCG@3.
    """
    records = {
        "c_sec2": _make_record("c_sec2", "p_sec2", VER_ELIGIBLE_1, "2", "Definitions", "Section 2 defines consumer."),
        "c_sec2_1_a": _make_record("c_sec2_1_a", "p_sec2_1_a", VER_ELIGIBLE_1, "2(1)(a)", "Consumer definition", "Section 2(1)(a) complainant."),
        "c_rule5": _make_record("c_rule5", "p_rule5", VER_ELIGIBLE_1, "5", "Rule 5 Procedure", "Rule 5 pecuniary fee."),
        "c_def": _make_record("c_def", "p_def", VER_ELIGIBLE_1, "2(7)", "Consumer", "Consumer buys goods for consideration."),
        "c_sec34": _make_record("c_sec34", "p_sec34", VER_ELIGIBLE_1, "34", "District Commission", "Jurisdiction up to fifty lakh."),
        "c_sec35": _make_record("c_sec35", "p_sec35", VER_ELIGIBLE_1, "35", "Filing Complaint", "Manner of filing complaint."),
        "c_linked": _make_record("c_linked", "p_linked", VER_ELIGIBLE_2, "47", "State Commission", "Appeals from District Commission."),
        "c_inelig": _make_record("c_inelig", "p_inelig", VER_INELIGIBLE, "10", "Repealed 1986", "Old repealed text."),
    }
    resolver = InMemoryChunkTextResolver(records)

    dataset = [
        ("Section 2 definitions", {"c_sec2"}, [_make_hit("c_sec34", "p_sec34", VER_ELIGIBLE_1, "34", 0.7)], [FullTextHit(chunk_id="c_sec2", provision_id="p_sec2", provision_version_id=VER_ELIGIBLE_1, section_number="2", rank=1, score=0.9)]),
        ("Section 2(1)(a) complainant", {"c_sec2_1_a"}, [_make_hit("c_sec2", "p_sec2", VER_ELIGIBLE_1, "2", 0.75)], [FullTextHit(chunk_id="c_sec2_1_a", provision_id="p_sec2_1_a", provision_version_id=VER_ELIGIBLE_1, section_number="2(1)(a)", rank=1, score=0.95)]),
        ("Rule 5 fee", {"c_rule5"}, [_make_hit("c_sec35", "p_sec35", VER_ELIGIBLE_1, "35", 0.65)], [FullTextHit(chunk_id="c_rule5", provision_id="p_rule5", provision_version_id=VER_ELIGIBLE_1, section_number="5", rank=1, score=0.9)]),
        ("Who is a consumer for consideration?", {"c_def"}, [_make_hit("c_def", "p_def", VER_ELIGIBLE_1, "2(7)", 0.92)], [FullTextHit(chunk_id="c_def", provision_id="p_def", provision_version_id=VER_ELIGIBLE_1, section_number="2(7)", rank=1, score=0.8)]),
        ("Where to file a consumer complaint under fifty lakh?", {"c_sec34"}, [_make_hit("c_sec34", "p_sec34", VER_ELIGIBLE_1, "34", 0.88)], []),
        ("District Commission jurisdiction fifty lakh", {"c_sec34"}, [_make_hit("c_sec34", "p_sec34", VER_ELIGIBLE_1, "34", 0.85)], [FullTextHit(chunk_id="c_sec34", provision_id="p_sec34", provision_version_id=VER_ELIGIBLE_1, section_number="34", rank=1, score=0.9)]),
        ("Appeal from District Commission", {"c_sec34", "c_linked"}, [_make_hit("c_sec34", "p_sec34", VER_ELIGIBLE_1, "34", 0.85)], [FullTextHit(chunk_id="c_sec34", provision_id="p_sec34", provision_version_id=VER_ELIGIBLE_1, section_number="34", rank=1, score=0.85)]),
        ("Filing complaint with pending relation", {"c_sec35"}, [_make_hit("c_sec35", "p_sec35", VER_ELIGIBLE_1, "35", 0.82)], [FullTextHit(chunk_id="c_sec35", provision_id="p_sec35", provision_version_id=VER_ELIGIBLE_1, section_number="35", rank=1, score=0.8)]),
        ("Temporally ineligible target", {"c_sec35"}, [_make_hit("c_sec35", "p_sec35", VER_ELIGIBLE_1, "35", 0.82)], [FullTextHit(chunk_id="c_sec35", provision_id="p_sec35", provision_version_id=VER_ELIGIBLE_1, section_number="35", rank=1, score=0.8)]),
        ("Duplicate hit across semantic and FTS", {"c_def"}, [_make_hit("c_def", "p_def", VER_ELIGIBLE_1, "2(7)", 0.88)], [FullTextHit(chunk_id="c_def", provision_id="p_def", provision_version_id=VER_ELIGIBLE_1, section_number="2(7)", rank=1, score=0.85)]),
    ]

    sem_hits_map = {q: sh for q, _, sh, _ in dataset}
    fts_hits_map = {q: fh for q, _, _, fh in dataset}

    qdrant = _StubQdrantService(hits_by_query=sem_hits_map)
    settings = Settings(ENVIRONMENT="test", RAG_TOP_K=3, FULLTEXT_TOP_K=3, FINAL_EVIDENCE_LIMIT=3, RRF_K=60, MAX_RELATION_EXPANSIONS=2)
    sem_ret = SemanticRetriever(settings, _StubEmbeddingService(), qdrant, resolver)
    fts_client = InMemoryFullTextSearchClient(fts_hits_map)
    rel_client = InMemoryRelationExpansionClient(
        inspected=[
            InspectedRelation(relation_id="r1", relation_type="REFERS_TO", source_provision_id="p_sec34", target_provision_id="p_linked", verification_status="VERIFIED", included=True),
            InspectedRelation(relation_id="r2", relation_type="RELATED_TO", source_provision_id="p_sec35", target_provision_id="p_inelig", verification_status="PENDING_REVIEW", included=False, exclusion_reason="UNVERIFIED_RELATION"),
        ],
        linked=[
            LinkedChunkRecord(chunk_id="c_linked", provision_id="p_linked", provision_version_id=VER_ELIGIBLE_2, corpus_release_id=REL_ID, relation_id="r1", relation_type="REFERS_TO", source_provision_id="p_sec34", target_provision_id="p_linked", expansion_depth=1, reason="1-hop verified REFERS_TO"),
            LinkedChunkRecord(chunk_id="c_inelig", provision_id="p_inelig", provision_version_id=VER_INELIGIBLE, corpus_release_id=REL_ID, relation_id="r2", relation_type="RELATED_TO", source_provision_id="p_sec35", target_provision_id="p_inelig", expansion_depth=1, reason="Should be filtered"),
        ],
    )
    hybrid = HybridRetriever(settings, sem_ret, fts_client, rel_client)

    def eval_mode(mode: str) -> dict[str, float]:
        recalls, precisions, mrrs, ndcgs = [], [], [], []
        eligible = [VER_ELIGIBLE_1, VER_ELIGIBLE_2]
        for query, relevant, _, _ in dataset:
            qdrant.last_query = query
            if mode == "semantic_only":
                ev, _, _ = sem_ret.retrieve(query, REL_ID, top_k=3, eligible_provision_version_ids=eligible)
                ranked_ids = [e.chunk_id for e in ev]
            elif mode == "fulltext_only":
                res = fts_client.search_chunks(query, REL_ID, eligible, limit=3)
                ranked_ids = [h.chunk_id for h in res.results]
            elif mode == "hybrid_rrf":
                ev, _, _, _, _ = hybrid.retrieve_hybrid(query, REL_ID, eligible_provision_version_ids=eligible, top_k=3, enable_relation_expansion=False)
                ranked_ids = [e.chunk_id for e in ev]
            else:
                ev, _, _, _, _ = hybrid.retrieve_hybrid(query, REL_ID, eligible_provision_version_ids=eligible, top_k=3, enable_relation_expansion=True)
                ranked_ids = [e.chunk_id for e in ev]

            top = ranked_ids[:3]
            hits = [1 if cid in relevant else 0 for cid in top]
            recalls.append(sum(hits) / len(relevant))
            precisions.append(sum(hits) / len(top) if top else 0.0)
            rr = next((1.0 / (i + 1) for i, h in enumerate(hits) if h == 1), 0.0)
            mrrs.append(rr)
            dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
            idcg = sum(1.0 / math.log2(i + 2) for i in range(min(len(relevant), 3)))
            ndcgs.append(dcg / idcg if idcg > 0 else 0.0)

        n = len(dataset)
        return {
            "recall_at_3": round(sum(recalls) / n, 4),
            "precision_at_3": round(sum(precisions) / n, 4),
            "mrr": round(sum(mrrs) / n, 4),
            "ndcg_at_3": round(sum(ndcgs) / n, 4),
        }

    metrics = {m: eval_mode(m) for m in ("semantic_only", "fulltext_only", "hybrid_rrf", "hybrid_rrf_plus_relations")}
    print("PHASE8_EVAL_METRICS:", json.dumps(metrics))
    assert metrics["hybrid_rrf"]["recall_at_3"] > metrics["semantic_only"]["recall_at_3"]
    assert metrics["hybrid_rrf_plus_relations"]["recall_at_3"] >= metrics["hybrid_rrf"]["recall_at_3"]
    assert metrics["hybrid_rrf_plus_relations"]["mrr"] >= 0.90


def test_strip_legal_identifiers_preserves_meaningful_terms_and_numbers():
    from app.retrieval.legal_identifier import strip_legal_identifiers

    ids, rem = strip_legal_identifiers("Section 34 fifty lakh")
    assert [i.canonical for i in ids] == ["SECTION:34"]
    assert rem == "fifty lakh"

    ids_only, rem_only = strip_legal_identifiers("section 34")
    assert [i.canonical for i in ids_only] == ["SECTION:34"]
    assert rem_only == ""

    ids_sub, rem_sub = strip_legal_identifiers("Section 34(1)(a)")
    assert [i.canonical for i in ids_sub] == ["SECTION:34(1)(a)"]
    assert rem_sub == ""

    ids_rule, rem_rule = strip_legal_identifiers("Rule 4(2) fee")
    assert [i.canonical for i in ids_rule] == ["RULE:4(2)"]
    assert rem_rule == "fee"

    ids_art, rem_art = strip_legal_identifiers("Art. 21 personal liberty")
    assert [i.canonical for i in ids_art] == ["ARTICLE:21"]
    assert rem_art == "personal liberty"

    ids_none, rem_none = strip_legal_identifiers("fifty lakh compensation 2020")
    assert ids_none == []
    assert rem_none == "fifty lakh compensation 2020"


def test_rrf_relation_null_score_global_limit_and_exclusion_trace():
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql://u:p@localhost:5432/jura",
        HYBRID_RETRIEVAL_ENABLED=True,
        RELATION_EXPANSION_ENABLED=True,
        MAX_RELATION_EXPANSIONS=1,
        RRF_K=60,
        SEMANTIC_TOP_K=5,
        FULLTEXT_TOP_K=5,
        FINAL_EVIDENCE_LIMIT=5,
    )
    records = {
        "c_both": _make_record("c_both", "p_1", VER_ELIGIBLE_1, "34", "Jurisdiction", "Both semantic and FTS"),
        "c_sem_only": _make_record("c_sem_only", "p_2", VER_ELIGIBLE_1, "35", "Claims", "Semantic only"),
        "c_rel_1": _make_record("c_rel_1", "p_rel_1", VER_ELIGIBLE_2, "47", "Appeals", "Linked 1"),
        "c_rel_2": _make_record("c_rel_2", "p_rel_2", VER_ELIGIBLE_2, "48", "Transfer", "Linked 2"),
    }
    qdrant = _StubQdrantService({
        "Section 34 fifty lakh": [
            _make_hit("c_both", "p_1", VER_ELIGIBLE_1, "34", 0.90),
            _make_hit("c_sem_only", "p_2", VER_ELIGIBLE_1, "35", 0.80),
        ]
    })
    qdrant.last_query = "Section 34 fifty lakh"
    sem_ret = SemanticRetriever(settings, _StubEmbeddingService(), qdrant, InMemoryChunkTextResolver(records))
    fts_client = InMemoryFullTextSearchClient({
        "Section 34 fifty lakh": [
            FullTextHit(chunk_id="c_both", provision_id="p_1", provision_version_id=VER_ELIGIBLE_1, section_number="34", unit_type="SECTION", rank=1, score=0.95, exact_identifier_match=True, matched_identifier="SECTION:34"),
        ]
    })
    class _StubRelationClient:
        def expand_relations(self, corpus_release_id, eligible_provision_version_ids, source_provision_ids, max_expansions=5):
            from app.retrieval.relation_client import RelationExpandResult
            return RelationExpandResult(
                corpus_release_id=corpus_release_id,
                inspected_relations=[],
                linked_chunks=[
                    # Duplicate of initial result -> excluded as ALREADY_IN_INITIAL_RESULTS, does not consume limit
                    LinkedChunkRecord(chunk_id="c_both", provision_id="p_1", provision_version_id=VER_ELIGIBLE_1, corpus_release_id=REL_ID, relation_id="rel_dup_init", relation_type="REFERS_TO", source_provision_id="p_2", target_provision_id="p_1", expansion_depth=1, reason="dup initial"),
                    # First eligible linked -> included (consumes global limit 1/1)
                    LinkedChunkRecord(chunk_id="c_rel_1", provision_id="p_rel_1", provision_version_id=VER_ELIGIBLE_2, corpus_release_id=REL_ID, relation_id="rel_ok_1", relation_type="REFERS_TO", source_provision_id="p_1", target_provision_id="p_rel_1", expansion_depth=1, reason="1-hop REFERS_TO"),
                    # Duplicate linked chunk -> excluded as DUPLICATE_LINKED_EVIDENCE
                    LinkedChunkRecord(chunk_id="c_rel_1", provision_id="p_rel_1", provision_version_id=VER_ELIGIBLE_2, corpus_release_id=REL_ID, relation_id="rel_dup_linked", relation_type="DEFINES", source_provision_id="p_2", target_provision_id="p_rel_1", expansion_depth=1, reason="dup linked"),
                    # Exceeds global limit 1 -> excluded as EXPANSION_LIMIT_REACHED
                    LinkedChunkRecord(chunk_id="c_rel_2", provision_id="p_rel_2", provision_version_id=VER_ELIGIBLE_2, corpus_release_id=REL_ID, relation_id="rel_over_limit", relation_type="INTERPRETS", source_provision_id="p_2", target_provision_id="p_rel_2", expansion_depth=1, reason="over limit"),
                ],
            )

    rel_client = _StubRelationClient()
    hybrid = HybridRetriever(settings, sem_ret, fts_client, rel_client)
    ev, _, _, _, trace = hybrid.retrieve_hybrid(
        "Section 34 fifty lakh", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1, VER_ELIGIBLE_2], top_k=5
    )

    assert [e.chunk_id for e in ev] == ["c_both", "c_sem_only", "c_rel_1"]
    assert ev[0].rrf_score == pytest.approx(1.0 / 61.0 + 1.0 / 61.0)
    assert ev[1].rrf_score == pytest.approx(1.0 / 62.0)
    assert ev[2].rrf_score is None
    assert ev[2].relation_id == "rel_ok_1"
    assert ev[2].source_provision_id == "p_1"
    assert ev[2].expansion_depth == 1
    assert [r["expansion_depth"] for r in trace["final_ranked_evidence"]] == [0, 0, 1]
    assert trace["final_ranked_evidence"][2]["rrf_score"] is None
    reasons = [x["exclusion_reason"] for x in trace["linked_evidence_excluded"]]
    assert reasons == ["ALREADY_IN_INITIAL_RESULTS", "DUPLICATE_LINKED_EVIDENCE", "EXPANSION_LIMIT_REACHED"]


def test_exact_identifier_does_not_distort_rrf_and_preserves_original_ranks_and_tiebreak():
    from app.retrieval.fulltext_client import FullTextSearchResult

    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql://u:p@localhost:5432/jura",
        HYBRID_RETRIEVAL_ENABLED=True,
        RELATION_EXPANSION_ENABLED=False,
        RRF_K=60,
        SEMANTIC_TOP_K=5,
        FULLTEXT_TOP_K=5,
        FINAL_EVIDENCE_LIMIT=10,
    )
    records = {
        "c_both": _make_record("c_both", "p_1", VER_ELIGIBLE_1, "35", "Claims", "Both channels"),
        "c_sem_only": _make_record("c_sem_only", "p_2", VER_ELIGIBLE_1, "36", "Limitation", "Semantic only"),
        "c_fts_only": _make_record("c_fts_only", "p_3", VER_ELIGIBLE_1, "37", "Procedure", "FTS only"),
        "c_exact_only": _make_record("c_exact_only", "p_4", VER_ELIGIBLE_1, "34", "Jurisdiction", "Exact identifier only"),
    }
    qdrant = _StubQdrantService({
        "Section 34 fifty lakh": [
            _make_hit("c_both", "p_1", VER_ELIGIBLE_1, "35", 0.91),
            _make_hit("c_sem_only", "p_2", VER_ELIGIBLE_1, "36", 0.77),
        ]
    })
    qdrant.last_query = "Section 34 fifty lakh"
    sem_ret = SemanticRetriever(settings, _StubEmbeddingService(), qdrant, InMemoryChunkTextResolver(records))

    class _ExactAndFtsClient:
        def search_chunks(self, query, corpus_release_id, eligible_provision_version_ids, limit=10):
            return FullTextSearchResult(
                corpus_release_id=corpus_release_id,
                total_hits=2,
                results=[
                    FullTextHit(chunk_id="c_fts_only", provision_id="p_3", provision_version_id=VER_ELIGIBLE_1, section_number="37", unit_type="SECTION", rank=1, score=0.88),
                    FullTextHit(chunk_id="c_both", provision_id="p_1", provision_version_id=VER_ELIGIBLE_1, section_number="35", unit_type="SECTION", rank=2, score=0.44),
                ],
                exact_identifier_matches=[
                    FullTextHit(chunk_id="c_exact_only", provision_id="p_4", provision_version_id=VER_ELIGIBLE_1, section_number="34", unit_type="SECTION", rank=None, score=None, exact_identifier_match=True, matched_identifier="SECTION:34"),
                ],
            )

    hybrid = HybridRetriever(settings, sem_ret, _ExactAndFtsClient())
    ev, _, _, _, trace = hybrid.retrieve_hybrid(
        "Section 34 fifty lakh", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1], top_k=10
    )

    # Order: exact-identifier-priority (c_exact_only, rrf_score=None),
    # then non-exact RRF items: c_both (1/61 + 1/62), c_fts_only (1/61), c_sem_only (1/62)
    assert [e.chunk_id for e in ev] == ["c_exact_only", "c_both", "c_fts_only", "c_sem_only"]

    assert ev[0].semantic_rank is None and ev[0].semantic_score is None
    assert ev[0].full_text_rank is None and ev[0].full_text_score is None
    assert ev[0].rrf_score is None
    assert ev[0].exact_identifier_match is True
    assert ev[0].matched_identifier == "SECTION:34"
    assert ev[0].retrieval_origins == ["exact_identifier"]
    assert ev[0].retrieval_reason == "exact_identifier_priority"

    # Exact-only did NOT push c_fts_only from FTS rank 1 to rank 2
    assert ev[1].semantic_rank == 1 and ev[1].semantic_score == pytest.approx(0.91)
    assert ev[1].full_text_rank == 2 and ev[1].full_text_score == pytest.approx(0.44)
    assert ev[1].rrf_score == pytest.approx(1.0 / 61.0 + 1.0 / 62.0)

    assert ev[2].semantic_rank is None and ev[2].semantic_score is None
    assert ev[2].full_text_rank == 1 and ev[2].full_text_score == pytest.approx(0.88)
    assert ev[2].rrf_score == pytest.approx(1.0 / 61.0)

    assert ev[3].semantic_rank == 2 and ev[3].semantic_score == pytest.approx(0.77)
    assert ev[3].full_text_rank is None and ev[3].full_text_score is None
    assert ev[3].rrf_score == pytest.approx(1.0 / 62.0)

    assert trace["fused_results"][0]["semantic_score"] == pytest.approx(0.91)
    assert trace["fused_results"][0]["full_text_score"] == pytest.approx(0.44)
    assert trace["duplicate_evidence_origins"] == {"c_both": ["semantic", "fulltext"]}
    assert trace["exact_identifier_matches"][0]["exact_match_reason"] == "exact_metadata_match"

    # Deterministic tie-breaking for equal RRF scores: (-rrf_score, min_initial_rank, chunk_id)
    from app.models.rag_contracts import RetrievedChunkEvidence
    tie_fused = reciprocal_rank_fusion(
        [RetrievedChunkEvidence(chunk_id="c_b", point_id="pt-c_b", score=0.5, provision_id="p_b", provision_version_id=VER_ELIGIBLE_1)],
        [FullTextHit(chunk_id="c_a", provision_id="p_a", provision_version_id=VER_ELIGIBLE_1, rank=1, score=0.5)],
        rrf_k=60,
    )
    # Both have rrf_score=1/61 and min_initial_rank=1 -> lexicographical chunk_id tie-break: c_a before c_b
    assert [x["chunk_id"] for x in tie_fused] == ["c_a", "c_b"]

    # Empty retrieval does not fabricate ranking information
    empty_ev, _, _, _, empty_trace = hybrid.retrieve_hybrid("Section 34", REL_ID, eligible_provision_version_ids=[])
    assert empty_ev == []
    assert empty_trace["abstained"] is True
    assert "fused_results" not in empty_trace


def test_exact_identifier_priority_under_restrictive_limit_and_edge_cases():
    from app.retrieval.fulltext_client import FullTextSearchResult

    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql://u:p@localhost:5432/jura",
        HYBRID_RETRIEVAL_ENABLED=True,
        RELATION_EXPANSION_ENABLED=True,
        MAX_RELATION_EXPANSIONS=1,
        RRF_K=60,
        SEMANTIC_TOP_K=5,
        FULLTEXT_TOP_K=5,
        FINAL_EVIDENCE_LIMIT=2,
    )
    records = {
        "c_sem_1": _make_record("c_sem_1", "p_1", VER_ELIGIBLE_1, "10", "Other 1", "Semantic hit 1"),
        "c_sem_2": _make_record("c_sem_2", "p_2", VER_ELIGIBLE_1, "11", "Other 2", "Semantic hit 2"),
        "c_sem_3": _make_record("c_sem_3", "p_3", VER_ELIGIBLE_1, "12", "Other 3", "Semantic hit 3"),
        "c_sec34": _make_record("c_sec34", "p_34", VER_ELIGIBLE_1, "34", "Jurisdiction", "Section 34 text"),
        "c_rule4": _make_record("c_rule4", "p_r4", VER_ELIGIBLE_1, "4", "Fees", "Rule 4 text"),
        "c_inelig": _make_record("c_inelig", "p_99", VER_INELIGIBLE, "99", "Future", "Ineligible text"),
        "c_linked": _make_record("c_linked", "p_47", VER_ELIGIBLE_2, "47", "Appeals", "Linked appeal text"),
    }
    qdrant = _StubQdrantService({
        "Section 34": [
            _make_hit("c_sem_1", "p_1", VER_ELIGIBLE_1, "10", 0.95),
            _make_hit("c_sem_2", "p_2", VER_ELIGIBLE_1, "11", 0.90),
            _make_hit("c_sem_3", "p_3", VER_ELIGIBLE_1, "12", 0.85),
        ],
        "Section 34 and Rule 4": [
            _make_hit("c_sem_1", "p_1", VER_ELIGIBLE_1, "10", 0.95),
            _make_hit("c_rule4", "p_r4", VER_ELIGIBLE_1, "4", 0.80),
        ],
        "Section 999": [
            _make_hit("c_sem_1", "p_1", VER_ELIGIBLE_1, "10", 0.95),
            _make_hit("c_sem_2", "p_2", VER_ELIGIBLE_1, "11", 0.90),
        ],
    })
    sem_ret = SemanticRetriever(settings, _StubEmbeddingService(), qdrant, InMemoryChunkTextResolver(records))

    class _ExactClient:
        def search_chunks(self, query, corpus_release_id, eligible_provision_version_ids, limit=10):
            if query == "Section 34":
                return FullTextSearchResult(
                    corpus_release_id=corpus_release_id,
                    total_hits=0,
                    results=[],
                    exact_identifier_matches=[
                        FullTextHit(chunk_id="c_sec34", provision_id="p_34", provision_version_id=VER_ELIGIBLE_1, section_number="34", unit_type="SECTION", rank=None, score=None, exact_identifier_match=True, matched_identifier="SECTION:34"),
                        # Ineligible exact match must be excluded
                        FullTextHit(chunk_id="c_inelig", provision_id="p_99", provision_version_id=VER_INELIGIBLE, section_number="34", unit_type="SECTION", rank=None, score=None, exact_identifier_match=True, matched_identifier="SECTION:34"),
                    ],
                )
            if query == "Section 34 and Rule 4":
                return FullTextSearchResult(
                    corpus_release_id=corpus_release_id,
                    total_hits=0,
                    results=[],
                    exact_identifier_matches=[
                        FullTextHit(chunk_id="c_sec34", provision_id="p_34", provision_version_id=VER_ELIGIBLE_1, section_number="34", unit_type="SECTION", rank=None, score=None, exact_identifier_match=True, matched_identifier="SECTION:34"),
                        # Duplicate of semantic RRF hit c_rule4 -> must not duplicate
                        FullTextHit(chunk_id="c_rule4", provision_id="p_r4", provision_version_id=VER_ELIGIBLE_1, section_number="4", unit_type="RULE", rank=None, score=None, exact_identifier_match=True, matched_identifier="RULE:4"),
                    ],
                )
            return FullTextSearchResult(corpus_release_id=corpus_release_id, total_hits=0, results=[], exact_identifier_matches=[])

    rel_client = InMemoryRelationExpansionClient(
        inspected=[InspectedRelation(relation_id="r1", relation_type="REFERS_TO", source_provision_id="p_34", target_provision_id="p_47", verification_status="VERIFIED", included=True)],
        linked=[LinkedChunkRecord(chunk_id="c_linked", provision_id="p_47", provision_version_id=VER_ELIGIBLE_2, corpus_release_id=REL_ID, relation_id="r1", relation_type="REFERS_TO", source_provision_id="p_34", target_provision_id="p_47", expansion_depth=1, reason="1-hop REFERS_TO")],
    )
    hybrid = HybridRetriever(settings, sem_ret, _ExactClient(), rel_client)

    # 1 & 4 & 6 & 7: Exact-only c_sec34 survives FINAL_EVIDENCE_LIMIT=2 ahead of c_sem_2/c_sem_3;
    # ineligible c_inelig is excluded; c_linked follows at expansion_depth=1 with rrf_score=None.
    qdrant.last_query = "Section 34"
    ev1, _, _, _, trace1 = hybrid.retrieve_hybrid("Section 34", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1, VER_ELIGIBLE_2])
    assert [e.chunk_id for e in ev1] == ["c_sec34", "c_sem_1", "c_linked"]
    assert ev1[0].rrf_score is None
    assert ev1[0].retrieval_reason == "exact_identifier_priority"
    assert ev1[1].rrf_score == pytest.approx(1.0 / 61.0)
    assert ev1[2].rrf_score is None and ev1[2].expansion_depth == 1
    assert "c_inelig" not in [e.chunk_id for e in ev1]

    # 2 & 3: Multiple exact matches (c_rule4 in RRF + c_sec34 exact-only), no duplication, deterministic order
    qdrant.last_query = "Section 34 and Rule 4"
    ev2, _, _, _, _ = hybrid.retrieve_hybrid("Section 34 and Rule 4", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1, VER_ELIGIBLE_2], enable_relation_expansion=False)
    assert [e.chunk_id for e in ev2] == ["c_rule4", "c_sec34"]
    assert ev2[0].rrf_score == pytest.approx(1.0 / 62.0)
    assert ev2[0].retrieval_reason == "exact_identifier_priority"
    assert ev2[1].rrf_score is None

    # 5: Missing exact match (Section 999) leaves normal RRF order untouched
    qdrant.last_query = "Section 999"
    ev3, _, _, _, _ = hybrid.retrieve_hybrid("Section 999", REL_ID, eligible_provision_version_ids=[VER_ELIGIBLE_1], enable_relation_expansion=False)
    assert [e.chunk_id for e in ev3] == ["c_sem_1", "c_sem_2"]
    assert ev3[0].retrieval_reason == "initial_hybrid_rrf"
