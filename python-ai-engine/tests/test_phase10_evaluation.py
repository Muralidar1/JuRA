"""
tests/test_phase10_evaluation.py

Phase 10 Reproducible Evaluation Framework tests:
- Dataset schema validation, duplicate detection, review-status enforcement
- Corpus release & provision-version validation
- Deterministic grouped splits & held-out test protection
- All retrieval, temporal, grounding, safety, and latency metrics
- Baseline isolation (B0=NOT_REPRODUCIBLE, B1..B5)
- Experiment persistence, secret scrubbing, error analysis, and report generation
- Synthetic fixture smoke run (explicitly labeled synthetic) + real unreviewed dataset run
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.config.settings import Settings
from app.evaluation.dataset import (
    AuthoritativeCitationSpec,
    EvaluationCase,
    EvaluationDataset,
    filter_scored_cases,
    load_dataset,
)
from app.evaluation.error_analysis import analyze_errors
from app.evaluation.metrics import CaseExecutionOutcome, compute_metrics
from app.evaluation.reporter import generate_markdown_report
from app.evaluation.runner import run_baseline_experiment
from app.evaluation.splitter import build_grouped_splits, load_split_manifest, select_split_cases
from app.evaluation.tracker import save_experiment_record, scrub_secrets
from app.models.rag_contracts import RetrievedChunkEvidence
from app.rag.rag_service import BasicRagService
from app.retrieval.fulltext_client import FullTextHit, InMemoryFullTextSearchClient
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.relation_client import InMemoryRelationExpansionClient, InspectedRelation, LinkedChunkRecord
from app.retrieval.retriever import HydratedChunkRecord, InMemoryChunkTextResolver, SemanticRetriever


REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DS_PATH = REPO_ROOT / "python-ai-engine" / "evaluation" / "datasets" / "jura_eval_v1.0.json"
EVAL_SPLITS_PATH = REPO_ROOT / "python-ai-engine" / "evaluation" / "datasets" / "jura_eval_v1.0_splits.json"
REL_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
VER_1 = "44444444-4444-4444-8444-444444444001"
VER_2 = "44444444-4444-4444-8444-444444444002"
VER_INELIG = "44444444-4444-4444-8444-444444444999"


def _src() -> AuthoritativeCitationSpec:
    return AuthoritativeCitationSpec(
        instrument_title="Consumer Protection Act, 2019",
        provision_ref="Section 34(1)",
        source_document="CPA 2019 Gazette",
        verification_date="2026-12-01",
    )


def _approved_case(
    cid: str,
    question: str,
    group: str = "g1",
    expected_ev: list[str] | None = None,
    expected_vers: list[str] | None = None,
    status: str = "ANSWERED",
    cat: str = "ordinary",
) -> EvaluationCase:
    return EvaluationCase(
        case_id=cid,
        question=question,
        category=cat,  # type: ignore[arg-type]
        leakage_group=group,
        date_facts={"TRANSACTION_DATE": "2021-05-10"} if status != "NEEDS_FACTS" else {},
        expected_provision_version_ids=expected_vers if expected_vers is not None else [VER_1],
        expected_evidence_ids=expected_ev if expected_ev is not None else ["c1"],
        expected_answer_status=status,  # type: ignore[arg-type]
        reviewer_notes="Synthetic fixture case for evaluation framework unit test.",
        authoritative_sources=[_src()] if status not in {"INSUFFICIENT_EVIDENCE", "NEEDS_FACTS"} else [],
        review_status="APPROVED",
        reviewer_id="synthetic-test-reviewer",
        review_timestamp="2026-12-01T00:00:00Z",
        dataset_version="1.0.0-synthetic",
    )


def test_real_50_case_dataset_schema_and_no_auto_approved_cases():
    ds = load_dataset(EVAL_DS_PATH)
    assert len(ds.cases) == 50
    assert ds.is_synthetic_fixture is False
    approved, excluded = filter_scored_cases(ds)
    assert len(approved) == 0
    assert len(excluded) == 50

    splits = load_split_manifest(EVAL_SPLITS_PATH)
    assert len(splits.development_case_ids) + len(splits.validation_case_ids) + len(splits.held_out_test_case_ids) == 50


def test_dataset_validation_rejects_duplicates_bad_release_bad_version_and_fake_approval(tmp_path):
    # Approved without reviewer_id fails
    with pytest.raises(ValueError, match="reviewer_id"):
        EvaluationCase(
            case_id="c1", question="q", category="ordinary", leakage_group="g",
            expected_answer_status="ANSWERED", reviewer_notes="n", authoritative_sources=[_src()],
            review_status="APPROVED", dataset_version="1.0",
        )

    # Duplicate case_id fails
    c = _approved_case("dup-1", "q1")
    with pytest.raises(ValueError, match="Duplicate case_id"):
        EvaluationDataset(dataset_name="d", dataset_version="1.0.0-synthetic", corpus_release_id=REL_ID, is_synthetic_fixture=True, cases=[c, c])

    # Unknown corpus release & invalid provision_version_id fail
    p = tmp_path / "ds.json"
    ds = EvaluationDataset(dataset_name="d", dataset_version="1.0.0-synthetic", corpus_release_id=REL_ID, is_synthetic_fixture=True, cases=[c])
    p.write_text(ds.model_dump_json(), encoding="utf-8")

    with pytest.raises(ValueError, match="Unknown corpus_release_id"):
        load_dataset(p, allowed_corpus_releases=["other-release"])
    with pytest.raises(ValueError, match="invalid provision_version_id"):
        load_dataset(p, allowed_corpus_releases=[REL_ID], allowed_provision_version_ids=[VER_2])


def test_split_reproducibility_leakage_grouping_and_held_out_protection():
    cases = [
        _approved_case("c1", "q1", group="grp_a"),
        _approved_case("c2", "q2", group="grp_a"),
        _approved_case("c3", "q3", group="grp_b"),
        _approved_case("c4", "q4", group="grp_c"),
        _approved_case("c5", "q5", group="grp_d"),
    ]
    ds = EvaluationDataset(dataset_name="d", dataset_version="1.0.0-synthetic", corpus_release_id=REL_ID, is_synthetic_fixture=True, cases=cases)
    s1 = build_grouped_splits(ds, seed=42)
    s2 = build_grouped_splits(ds, seed=42)
    assert s1.model_dump() == s2.model_dump()
    assert s1.group_assignments["grp_a"] in {"development", "validation", "held_out_test"}
    # c1 and c2 share grp_a -> must land in the same split
    for bucket in (s1.development_case_ids, s1.validation_case_ids, s1.held_out_test_case_ids):
        if "c1" in bucket:
            assert "c2" in bucket

    with pytest.raises(PermissionError, match="Held-out test set is protected"):
        select_split_cases(ds, s1, "held_out_test", allow_held_out_test=False)
    assert len(select_split_cases(ds, s1, "held_out_test", allow_held_out_test=True)) == len(s1.held_out_test_case_ids)


def test_metrics_calculation_empty_unresolved_and_error_analysis():
    empty_m = compute_metrics([], {}, k=5)
    assert empty_m.scored_case_count == 0
    assert empty_m.recall_at_k is None

    c_ans = _approved_case("c1", "q1", expected_ev=["e1", "e2"], expected_vers=[VER_1], status="ANSWERED", cat="temporal")
    c_abs = _approved_case("c2", "q2", expected_ev=[], expected_vers=[], status="INSUFFICIENT_EVIDENCE", cat="insufficient_evidence")
    c_unres = EvaluationCase(
        case_id="c3", question="q3", category="temporal", leakage_group="g3",
        expected_provision_version_ids=[VER_1], expected_answer_status="TEMPORAL_UNCERTAIN",
        authoritative_sources=[_src()],
        reviewer_notes="Unresolved rule.", review_status="APPROVED",
        reviewer_id="r", review_timestamp="2026-12-01T00:00:00Z", dataset_version="1.0.0-synthetic",
    )
    outcomes = {
        "c1": CaseExecutionOutcome(
            case_id="c1",
            retrieved_evidence_ids=["e2", "other", "e1"],
            validated_evidence_ids=["e2"],
            selected_provision_version_ids=[VER_1],
            answer_status="ANSWERED",
            total_citations=2,
            invalid_citations=1,
            invalid_citation_categories={"INVALID_QUOTATION": 1},
            evaluated_claim_support_flags=[True, False],
            retrieval_latency_ms=10.0,
            end_to_end_latency_ms=100.0,
        ),
        "c2": CaseExecutionOutcome(
            case_id="c2",
            retrieved_evidence_ids=[],
            answer_status="ANSWERED",  # unsafe answer on abstention case!
            retrieval_latency_ms=20.0,
            end_to_end_latency_ms=200.0,
        ),
        "c3": CaseExecutionOutcome(
            case_id="c3",
            temporal_unresolved=True,
            answer_status="TEMPORAL_UNCERTAIN",
            retrieval_latency_ms=5.0,
            end_to_end_latency_ms=50.0,
        ),
    }
    m = compute_metrics([c_ans, c_abs, c_unres], outcomes, k=2)
    assert m.recall_at_k == pytest.approx(0.5)  # e2 in top-2, e1 at rank 3
    assert m.precision_at_k == pytest.approx(0.5)  # 1/2
    assert m.mrr == pytest.approx(1.0)
    assert m.evidence_coverage == pytest.approx(0.5)
    assert m.temporal_accuracy == pytest.approx(1.0)
    assert m.temporal_unresolved_excluded == 1
    assert m.claim_citation_support == pytest.approx(0.5)
    assert m.invalid_citation_rate == pytest.approx(0.5)
    assert m.unsafe_answer_rate == pytest.approx(0.5)
    assert m.unnecessary_abstention_rate == pytest.approx(0.0)
    assert m.retrieval_latency_p50_ms == pytest.approx(10.0)
    assert m.e2e_latency_p95_ms is not None

    errs = analyze_errors([c_ans, c_abs], outcomes, k=2)
    assert any(e.category == "relevant_evidence_ranked_too_low" for e in errs.retrieval_errors)
    assert any(e.category == "invalid_citation_or_reference" for e in errs.grounding_errors)
    assert any("CAUSE_UNKNOWN" in e.detail for e in errs.grounding_errors)


def test_secret_scrubbing_and_synthetic_b0_to_b5_smoke_run(tmp_path):
    scrubbed = scrub_secrets({
        "api_key": "sk-secret",
        "internal_token": "tok-123",
        "db_url": "postgresql://user:supersecret@localhost:5432/jura",
        "rrf_k": 60,
    })
    assert scrubbed["api_key"] == "***REDACTED***"
    assert scrubbed["internal_token"] == "***REDACTED***"
    assert "supersecret" not in scrubbed["db_url"]
    assert scrubbed["rrf_k"] == 60

    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql://u:p@localhost:5432/jura",
        HYBRID_RETRIEVAL_ENABLED=True,
        RELATION_EXPANSION_ENABLED=True,
        RRF_K=60,
        MAX_RELATION_EXPANSIONS=2,
        FINAL_EVIDENCE_LIMIT=5,
    )
    records = {
        "c1": HydratedChunkRecord(chunk_id="c1", instrument_id="i1", provision_id="p1", provision_version_id=VER_1, document_id="d1", corpus_release_id=REL_ID, section_number="34", heading="Jurisdiction", page_start=1, page_end=1, chunk_text="District Commission shall have jurisdiction up to fifty lakh rupees."),
        "c_rel": HydratedChunkRecord(chunk_id="c_rel", instrument_id="i1", provision_id="p2", provision_version_id=VER_2, document_id="d1", corpus_release_id=REL_ID, section_number="47", heading="Appeals", page_start=2, page_end=2, chunk_text="State Commission hears appeals."),
    }

    class _StubEmb:
        def embed_text(self, _t): return [0.1, 0.2]

    class _StubQdrant:
        def search(self, limit, filters, **_kw):
            elig = set(filters.get("provision_version_id") or [])
            hits = [SimpleNamespace(point_id="pt-1", score=0.9, payload={"chunk_id": "c1", "corpus_release_id": REL_ID, "provision_id": "p1", "provision_version_id": VER_1, "section_number": "34"})]
            return [h for h in hits if not elig or h.payload["provision_version_id"] in elig][:limit]

    sem_ret = SemanticRetriever(settings, _StubEmb(), _StubQdrant(), InMemoryChunkTextResolver(records))
    fts = InMemoryFullTextSearchClient({"District Commission fifty lakh": [FullTextHit(chunk_id="c1", provision_id="p1", provision_version_id=VER_1, section_number="34", unit_type="SECTION", rank=1, score=0.8)]})
    rel = InMemoryRelationExpansionClient(
        inspected=[InspectedRelation(relation_id="r1", relation_type="REFERS_TO", source_provision_id="p1", target_provision_id="p2", verification_status="VERIFIED", included=True)],
        linked=[LinkedChunkRecord(chunk_id="c_rel", provision_id="p2", provision_version_id=VER_2, corpus_release_id=REL_ID, relation_id="r1", relation_type="REFERS_TO", source_provision_id="p1", target_provision_id="p2", expansion_depth=1, reason="1-hop")],
    )
    hybrid = HybridRetriever(settings, sem_ret, fts, rel)

    class _MockLlm:
        provider_name = "mock"
        model_name = "mock-v1"
        def generate_structured(self, **_kw):
            return json.dumps({
                "status": "ANSWERED",
                "answer_summary": "District Commission shall have jurisdiction up to fifty lakh rupees.",
                "claims": [{"statement": "District Commission shall have jurisdiction up to fifty lakh rupees.", "evidence_ids": ["c1"]}],
            })

    rag = BasicRagService(settings, sem_ret, llm_provider=_MockLlm(), hybrid_retriever=hybrid)
    ds = EvaluationDataset(
        dataset_name="synthetic_smoke",
        dataset_version="1.0.0-synthetic",
        corpus_release_id=REL_ID,
        is_synthetic_fixture=True,
        cases=[_approved_case("S1", "District Commission fifty lakh", expected_ev=["c1"], expected_vers=[VER_1])],
    )

    recs = []
    for bid in ("B0", "B1", "B2", "B3", "B4", "B5"):
        rec = run_baseline_experiment(
            repo_root=REPO_ROOT,
            baseline_id=bid,
            dataset=ds,
            settings=settings,
            semantic_retriever=sem_ret,
            hybrid_retriever=hybrid,
            rag_service=rag,
            temporal_resolver=lambda _c: ([VER_1, VER_2], False),
            all_release_version_ids=[VER_1, VER_2, VER_INELIG],
            k=5,
        )
        save_experiment_record(rec, tmp_path / f"{bid}.json")
        recs.append(rec)

    assert recs[0].baseline_status == "NOT_REPRODUCIBLE"
    assert recs[0].implemented is False
    assert recs[0].executed is False
    assert recs[0].scored is False
    for r in recs[1:]:
        assert r.baseline_status == "SYNTHETIC_SMOKE_EXECUTED"
        assert r.implemented is True
        assert r.executed is True
        assert r.scored is False
        assert r.approved_case_count == 1
        assert r.executed_case_count == 1
        assert r.excluded_case_count == 0
    assert recs[5].metrics.recall_at_k == pytest.approx(1.0)
    report = generate_markdown_report(ds, None, recs, output_path=tmp_path / "REPORT.md")
    assert "NOT_REPRODUCIBLE" in report
    assert "SYNTHETIC_SMOKE_EXECUTED" in report
    assert "Synthetic Smoke-Test Report (NOT Legal Benchmark Results)" in report
    assert "legal_chunker.py" in report

    # Real unreviewed development split must produce NOT_RUN (never REPRODUCED/SCORED)
    real_ds = load_dataset(EVAL_DS_PATH)
    real_splits = load_split_manifest(EVAL_SPLITS_PATH)
    with pytest.raises(ValueError, match="synthetic"):
        generate_markdown_report(real_ds, real_splits, recs)

    # Non-synthetic APPROVED case uses SCORED
    non_synth_ds = ds.model_copy(update={"is_synthetic_fixture": False})
    scored_b1 = run_baseline_experiment(
        repo_root=REPO_ROOT,
        baseline_id="B1",
        dataset=non_synth_ds,
        settings=settings,
        semantic_retriever=sem_ret,
        k=5,
    )
    assert scored_b1.baseline_status == "SCORED"
    assert scored_b1.scored is True

    unreviewed_b1 = run_baseline_experiment(
        repo_root=REPO_ROOT,
        baseline_id="B1",
        dataset=real_ds,
        split_manifest=real_splits,
        split_name="development",
        k=5,
    )
    assert unreviewed_b1.baseline_status == "NOT_RUN"
    assert unreviewed_b1.implemented is True
    assert unreviewed_b1.executed is False
    assert unreviewed_b1.scored is False
    assert unreviewed_b1.approved_case_count == 0
    assert unreviewed_b1.executed_case_count == 0
    assert unreviewed_b1.excluded_case_count == 25
    assert unreviewed_b1.metrics.recall_at_k is None
