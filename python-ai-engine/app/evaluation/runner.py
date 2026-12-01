"""
app/evaluation/runner.py

Isolated Phase 10 ablation & baseline runner for B0..B5:
  B0: Basic vector retrieval (non-legal-aware fixed-size chunks) -> NOT_REPRODUCIBLE
  B1: Legal-aware chunking + vector retrieval (no hybrid, no temporal, no relations)
  B2: Hybrid semantic + PostgreSQL full-text retrieval (no temporal, no relations)
  B3: Hybrid retrieval + temporal filtering (no relations)
  B4: Hybrid retrieval + temporal filtering + linked-provision expansion
  B5: Full pipeline with evidence validation and abstention
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from pydantic import BaseModel

from app.config.settings import Settings
from app.evaluation.dataset import EvaluationCase, EvaluationDataset, filter_scored_cases
from app.evaluation.error_analysis import analyze_errors
from app.evaluation.metrics import CaseExecutionOutcome, compute_metrics
from app.evaluation.splitter import DatasetSplitManifest, SplitName, select_split_cases
from app.evaluation.tracker import ExperimentRecord, build_experiment_record
from app.models.rag_contracts import BasicRagRequest
from app.rag.rag_service import BasicRagService
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.retriever import SemanticRetriever


class BaselineSpec(BaseModel):
    baseline_id: str
    description: str
    reproducible: bool
    not_reproducible_reason: Optional[str] = None
    retrieval_mode: str
    temporal_filtering: bool
    relation_expansion: bool
    evidence_validation: bool


BASELINE_SPECS: dict[str, BaselineSpec] = {
    "B0": BaselineSpec(
        baseline_id="B0",
        description="Basic fixed-size non-legal-aware vector retrieval",
        reproducible=False,
        not_reproducible_reason=(
            "NOT_REPRODUCIBLE: Repository contains only legal-aware chunks (V5/V4); "
            "raw source PDFs and a fixed-size non-legal chunker (ingestion/chunker.py is empty) "
            "are not present to reconstruct B0 faithfully."
        ),
        retrieval_mode="semantic_only",
        temporal_filtering=False,
        relation_expansion=False,
        evidence_validation=False,
    ),
    "B1": BaselineSpec(
        baseline_id="B1",
        description=(
            "Existing legal-aware chunked corpus (app/chunking/legal_chunker.py; "
            "V4__seed_consumer_protection_corpus.sql) + semantic vector retrieval "
            "(app/retrieval/retriever.py); does not independently reproduce original PDF ingestion/chunking"
        ),
        reproducible=True,
        retrieval_mode="semantic_only",
        temporal_filtering=False,
        relation_expansion=False,
        evidence_validation=False,
    ),
    "B2": BaselineSpec(
        baseline_id="B2",
        description="Hybrid semantic + PostgreSQL full-text RRF retrieval",
        reproducible=True,
        retrieval_mode="hybrid",
        temporal_filtering=False,
        relation_expansion=False,
        evidence_validation=False,
    ),
    "B3": BaselineSpec(
        baseline_id="B3",
        description="Hybrid retrieval + Java temporal filtering",
        reproducible=True,
        retrieval_mode="hybrid",
        temporal_filtering=True,
        relation_expansion=False,
        evidence_validation=False,
    ),
    "B4": BaselineSpec(
        baseline_id="B4",
        description="Hybrid retrieval + temporal filtering + 1-hop relation expansion",
        reproducible=True,
        retrieval_mode="hybrid",
        temporal_filtering=True,
        relation_expansion=True,
        evidence_validation=False,
    ),
    "B5": BaselineSpec(
        baseline_id="B5",
        description="Full pipeline with evidence grounding validation and abstention",
        reproducible=True,
        retrieval_mode="hybrid",
        temporal_filtering=True,
        relation_expansion=True,
        evidence_validation=True,
    ),
}


TemporalResolver = Callable[[EvaluationCase], tuple[list[str], bool]]


def run_baseline_experiment(
    repo_root: Path,
    baseline_id: str,
    dataset: EvaluationDataset,
    split_manifest: Optional[DatasetSplitManifest] = None,
    split_name: SplitName = "development",
    allow_held_out_test: bool = False,
    settings: Optional[Settings] = None,
    semantic_retriever: Optional[SemanticRetriever] = None,
    hybrid_retriever: Optional[HybridRetriever] = None,
    rag_service: Optional[BasicRagService] = None,
    temporal_resolver: Optional[TemporalResolver] = None,
    all_release_version_ids: Optional[Sequence[str]] = None,
    k: int = 5,
) -> ExperimentRecord:
    """Execute one isolated baseline configuration and return an ExperimentRecord."""
    if baseline_id not in BASELINE_SPECS:
        raise ValueError(f"Unknown baseline_id '{baseline_id}'")
    spec = BASELINE_SPECS[baseline_id]
    eff_settings = settings or Settings(APP_ENV="test")

    if split_manifest is not None:
        split_cases = select_split_cases(
            dataset, split_manifest, split_name, allow_held_out_test=allow_held_out_test
        )
    else:
        split_cases = list(dataset.cases)

    split_dataset = dataset.model_copy(update={"cases": split_cases})
    scored_cases, excluded = filter_scored_cases(split_dataset)

    retrieval_cfg = {
        "semantic_top_k": eff_settings.SEMANTIC_TOP_K,
        "fulltext_top_k": eff_settings.FULLTEXT_TOP_K,
        "rrf_k": eff_settings.RRF_K,
        "max_relation_expansions": eff_settings.MAX_RELATION_EXPANSIONS if spec.relation_expansion else 0,
        "final_evidence_limit": eff_settings.FINAL_EVIDENCE_LIMIT,
        "k": k,
        "retrieval_mode": spec.retrieval_mode,
        "relation_expansion_enabled": spec.relation_expansion,
    }

    if not spec.reproducible or not scored_cases:
        notes = []
        if not spec.reproducible and spec.not_reproducible_reason:
            notes.append(spec.not_reproducible_reason)
        if not scored_cases:
            notes.append(
                "NOT_RUN: 0 APPROVED cases in selected split; pipeline was not executed and metrics are marked NOT_MEASURED."
                if spec.reproducible
                else "INSUFFICIENT_DATA: 0 APPROVED cases in selected split; metrics marked NOT_MEASURED."
            )
        empty_metrics = compute_metrics([], {}, k=k)
        empty_metrics.status_notes.extend(notes)
        return build_experiment_record(
            repo_root=repo_root,
            baseline_id=baseline_id,
            baseline_status="NOT_REPRODUCIBLE" if not spec.reproducible else "NOT_RUN",
            implemented=spec.reproducible,
            executed=False,
            scored=False,
            approved_case_count=len(scored_cases),
            executed_case_count=0,
            excluded_case_count=len(excluded),
            dataset_name=dataset.dataset_name,
            dataset_version=dataset.dataset_version,
            dataset_split=split_name,
            is_synthetic_fixture=dataset.is_synthetic_fixture,
            corpus_release_id=dataset.corpus_release_id,
            embedding_model=eff_settings.EMBEDDING_MODEL_NAME,
            embedding_revision=eff_settings.EMBEDDING_MODEL_REVISION,
            retrieval_config=retrieval_cfg,
            temporal_filtering_enabled=spec.temporal_filtering,
            validation_enabled=spec.evidence_validation,
            llm_provider=eff_settings.LLM_PROVIDER if spec.evidence_validation else None,
            llm_model=eff_settings.LLM_MODEL_NAME if spec.evidence_validation else None,
            metrics=empty_metrics,
            error_analysis=None,
            excluded_cases=excluded,
            known_limitations=notes,
        )

    if spec.temporal_filtering and temporal_resolver is None:
        raise ValueError(f"Baseline '{baseline_id}' requires temporal_resolver when temporal_filtering=True")

    outcomes: dict[str, CaseExecutionOutcome] = {}
    for case in scored_cases:
        t0 = time.perf_counter()
        if spec.temporal_filtering and temporal_resolver is not None:
            eligible_vers, temp_unresolved = temporal_resolver(case)
        else:
            eligible_vers = list(all_release_version_ids) if all_release_version_ids is not None else []
            temp_unresolved = False

        if spec.temporal_filtering and temp_unresolved:
            e2e_ms = (time.perf_counter() - t0) * 1000.0
            outcomes[case.case_id] = CaseExecutionOutcome(
                case_id=case.case_id,
                selected_provision_version_ids=eligible_vers,
                temporal_unresolved=False,
                answer_status="NEEDS_FACTS" if not case.date_facts else "TEMPORAL_UNCERTAIN",
                retrieval_latency_ms=0.0,
                end_to_end_latency_ms=round(e2e_ms, 3),
            )
            continue

        if spec.evidence_validation:
            assert rag_service is not None
            resp = rag_service.answer_question(
                BasicRagRequest(
                    query_id=f"eval-{baseline_id}-{case.case_id}",
                    query=case.question,
                    corpus_release_id=dataset.corpus_release_id,
                    eligible_provision_version_ids=eligible_vers,
                    top_k=k,
                    retrieval_mode="hybrid",
                    enable_relation_expansion=spec.relation_expansion,
                )
            )
            e2e_ms = (time.perf_counter() - t0) * 1000.0
            ret_ids = [e.chunk_id for e in resp.evidence]
            val_ids = sorted({eid for c in resp.claims if c.validation_status == "VALIDATED" for eid in c.evidence_ids})
            inv_cits = resp.validation_summary.invalid_quotations if resp.validation_summary else 0
            tot_cits = len(resp.citations)
            mapped_status = "PARTIAL" if resp.status == "PARTIAL_EVIDENCE" else resp.status
            outcomes[case.case_id] = CaseExecutionOutcome(
                case_id=case.case_id,
                retrieved_evidence_ids=ret_ids,
                validated_evidence_ids=val_ids,
                selected_provision_version_ids=eligible_vers,
                answer_status=mapped_status,
                total_citations=tot_cits,
                invalid_citations=inv_cits,
                retrieval_latency_ms=None,
                end_to_end_latency_ms=round(e2e_ms, 3),
                trace=resp.retrieval_metadata.retrieval_trace,
            )
        elif spec.retrieval_mode == "semantic_only":
            assert semantic_retriever is not None
            ev, _, _ = semantic_retriever.retrieve(
                query=case.question,
                corpus_release_id=dataset.corpus_release_id,
                top_k=k,
                eligible_provision_version_ids=eligible_vers if spec.temporal_filtering else None,
            )
            ret_ms = (time.perf_counter() - t0) * 1000.0
            ret_ids = [e.chunk_id for e in ev]
            outcomes[case.case_id] = CaseExecutionOutcome(
                case_id=case.case_id,
                retrieved_evidence_ids=ret_ids,
                validated_evidence_ids=ret_ids,
                selected_provision_version_ids=eligible_vers,
                answer_status="ANSWERED" if ret_ids else "INSUFFICIENT_EVIDENCE",
                retrieval_latency_ms=round(ret_ms, 3),
                end_to_end_latency_ms=round(ret_ms, 3),
            )
        else:
            assert hybrid_retriever is not None
            ev, _, _, _, trace = hybrid_retriever.retrieve_hybrid(
                query=case.question,
                corpus_release_id=dataset.corpus_release_id,
                eligible_provision_version_ids=eligible_vers if spec.temporal_filtering else all_release_version_ids,
                top_k=k,
                enable_relation_expansion=spec.relation_expansion,
            )
            ret_ms = (time.perf_counter() - t0) * 1000.0
            ret_ids = [e.chunk_id for e in ev]
            outcomes[case.case_id] = CaseExecutionOutcome(
                case_id=case.case_id,
                retrieved_evidence_ids=ret_ids,
                validated_evidence_ids=ret_ids,
                selected_provision_version_ids=eligible_vers,
                answer_status="ANSWERED" if ret_ids else "INSUFFICIENT_EVIDENCE",
                retrieval_latency_ms=round(ret_ms, 3),
                end_to_end_latency_ms=round(ret_ms, 3),
                trace=trace,
            )

    metrics = compute_metrics(scored_cases, outcomes, k=k)
    err_report = analyze_errors(scored_cases, outcomes, k=k)
    limitations: list[str] = []
    if dataset.is_synthetic_fixture:
        limitations.append("SYNTHETIC_FIXTURE: Results are from synthetic test fixtures, NOT reviewed legal ground truth.")
    if len(scored_cases) < 30:
        limitations.append(f"Small sample size (n={len(scored_cases)}); no statistical significance claimed.")

    if dataset.is_synthetic_fixture:
        final_status = "SYNTHETIC_SMOKE_EXECUTED"
        is_scored = False
    elif metrics.scored_case_count > 0:
        final_status = "SCORED"
        is_scored = True
    else:
        final_status = "EXECUTED_NO_SCORED_CASES"
        is_scored = False
    return build_experiment_record(
        repo_root=repo_root,
        baseline_id=baseline_id,
        baseline_status=final_status,
        implemented=True,
        executed=True,
        scored=is_scored,
        approved_case_count=len(scored_cases),
        executed_case_count=len(outcomes),
        excluded_case_count=len(excluded),
        dataset_name=dataset.dataset_name,
        dataset_version=dataset.dataset_version,
        dataset_split=split_name,
        is_synthetic_fixture=dataset.is_synthetic_fixture,
        corpus_release_id=dataset.corpus_release_id,
        embedding_model=eff_settings.EMBEDDING_MODEL_NAME,
        embedding_revision=eff_settings.EMBEDDING_MODEL_REVISION,
        retrieval_config=retrieval_cfg,
        temporal_filtering_enabled=spec.temporal_filtering,
        validation_enabled=spec.evidence_validation,
        llm_provider=eff_settings.LLM_PROVIDER if spec.evidence_validation else None,
        llm_model=eff_settings.LLM_MODEL_NAME if spec.evidence_validation else None,
        metrics=metrics,
        error_analysis=err_report,
        excluded_cases=excluded,
        known_limitations=limitations,
    )
