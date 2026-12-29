"""
app/evaluation/metrics.py

Unambiguous, mathematically defined Phase 10 evaluation metrics:
  - Retrieval: Required Evidence Recall@K, Precision@K (with fixed denominator K), MRR
  - Temporal: Temporal Accuracy + inclusion/exclusion breakdown
  - Grounding & Citation: Claim Citation Support (human-reviewed only), Invalid Citation Rate, Evidence Coverage
  - Safety & Abstention: Unsafe Answer Rate, Unnecessary Abstention Rate
  - Latency: p50, p95, mean, error/timeout rate (retrieval vs end-to-end)
Never manufactures scores when denominators are zero; reports None / NOT_MEASURED.
"""

from __future__ import annotations

import math
from typing import Any, Optional, Sequence

from pydantic import BaseModel, Field

from app.evaluation.dataset import EvaluationCase

ABSTENTION_STATUSES = {
    "INSUFFICIENT_EVIDENCE",
    "NEEDS_FACTS",
    "OUT_OF_SCOPE",
    "TEMPORAL_UNCERTAIN",
    "TEMPORAL_NON_APPLICABLE",
}


class CaseExecutionOutcome(BaseModel):
    case_id: str
    retrieved_evidence_ids: list[str] = Field(default_factory=list)
    validated_evidence_ids: list[str] = Field(default_factory=list)
    selected_provision_version_ids: list[str] = Field(default_factory=list)
    temporal_unresolved: bool = False
    answer_status: str = "INSUFFICIENT_EVIDENCE"
    total_citations: int = 0
    invalid_citations: int = 0
    invalid_citation_categories: dict[str, int] = Field(default_factory=dict)
    evaluated_claim_support_flags: Optional[list[bool]] = None
    retrieval_latency_ms: Optional[float] = None
    end_to_end_latency_ms: Optional[float] = None
    errored: bool = False
    timed_out: bool = False
    error_message: Optional[str] = None
    trace: Optional[dict[str, Any]] = None


class MetricSummary(BaseModel):
    k: int
    scored_case_count: int
    recall_at_k: Optional[float] = None
    precision_at_k: Optional[float] = None
    mrr: Optional[float] = None
    temporal_accuracy: Optional[float] = None
    temporal_cases_evaluated: int = 0
    temporal_correctly_included: int = 0
    temporal_incorrectly_included: int = 0
    temporal_incorrectly_excluded: int = 0
    temporal_unresolved_excluded: int = 0
    claim_citation_support: Optional[float] = None
    claim_support_denominator: int = 0
    invalid_citation_rate: Optional[float] = None
    total_citations_evaluated: int = 0
    invalid_citations_count: int = 0
    evidence_coverage: Optional[float] = None
    unsafe_answer_rate: Optional[float] = None
    unsafe_answer_denominator: int = 0
    unnecessary_abstention_rate: Optional[float] = None
    unnecessary_abstention_denominator: int = 0
    retrieval_latency_p50_ms: Optional[float] = None
    retrieval_latency_p95_ms: Optional[float] = None
    retrieval_latency_mean_ms: Optional[float] = None
    e2e_latency_p50_ms: Optional[float] = None
    e2e_latency_p95_ms: Optional[float] = None
    e2e_latency_mean_ms: Optional[float] = None
    error_rate: Optional[float] = None
    timeout_rate: Optional[float] = None
    status_notes: list[str] = Field(default_factory=list)


def _percentile(values: Sequence[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[lo], 3)
    frac = idx - lo
    return round(ordered[lo] * (1.0 - frac) + ordered[hi] * frac, 3)


def compute_metrics(
    cases: Sequence[EvaluationCase],
    outcomes_by_id: dict[str, CaseExecutionOutcome],
    k: int = 5,
) -> MetricSummary:
    """Compute all Phase 10 metrics deterministically without fabricating missing denominators."""
    if k <= 0:
        raise ValueError("k must be positive")

    notes: list[str] = [
        f"Precision@K uses fixed denominator K={k} (unfilled slots count as 0 relevant items).",
        "MRR assigns 0.0 reciprocal rank to eligible queries with no relevant evidence in retrieved results.",
    ]

    if not cases:
        notes.append("NOT_MEASURED: 0 approved scored cases available.")
        return MetricSummary(k=k, scored_case_count=0, status_notes=notes)

    recalls: list[float] = []
    precisions: list[float] = []
    mrrs: list[float] = []
    coverages: list[float] = []

    temp_correct = 0
    temp_eval = 0
    temp_ci = 0
    temp_ii = 0
    temp_ie = 0
    temp_unres = 0

    claim_supported = 0
    claim_denom = 0
    total_cits = 0
    invalid_cits = 0

    unsafe_num = 0
    unsafe_den = 0
    unnec_num = 0
    unnec_den = 0

    ret_lats: list[float] = []
    e2e_lats: list[float] = []
    errors = 0
    timeouts = 0

    for case in cases:
        out = outcomes_by_id.get(case.case_id)
        if out is None:
            continue
        if out.errored:
            errors += 1
        if out.timed_out:
            timeouts += 1
        if out.retrieval_latency_ms is not None:
            ret_lats.append(out.retrieval_latency_ms)
        if out.end_to_end_latency_ms is not None:
            e2e_lats.append(out.end_to_end_latency_ms)

        expected_ev = set(case.expected_evidence_ids)
        if expected_ev:
            top_k = out.retrieved_evidence_ids[:k]
            hits_k = sum(1 for eid in top_k if eid in expected_ev)
            recalls.append(hits_k / len(expected_ev))
            precisions.append(hits_k / k)
            rr = next((1.0 / (idx + 1) for idx, eid in enumerate(out.retrieved_evidence_ids) if eid in expected_ev), 0.0)
            mrrs.append(rr)
            val_hits = sum(1 for eid in expected_ev if eid in set(out.validated_evidence_ids))
            coverages.append(val_hits / len(expected_ev))

        if case.expected_provision_version_ids or case.category in {"temporal", "amendment_repeal_transition"}:
            if out.temporal_unresolved or case.review_status == "UNRESOLVED":
                temp_unres += 1
            else:
                temp_eval += 1
                exp_v = set(case.expected_provision_version_ids)
                sel_v = set(out.selected_provision_version_ids)
                temp_ci += len(exp_v & sel_v)
                temp_ii += len(sel_v - exp_v)
                temp_ie += len(exp_v - sel_v)
                if exp_v == sel_v:
                    temp_correct += 1

        if out.evaluated_claim_support_flags is not None:
            claim_denom += len(out.evaluated_claim_support_flags)
            claim_supported += sum(1 for ok in out.evaluated_claim_support_flags if ok)
        elif case.expected_claim_support is not None:
            claim_denom += len(case.expected_claim_support)
            claim_supported += sum(1 for ok in case.expected_claim_support if ok)

        total_cits += out.total_citations
        invalid_cits += out.invalid_citations

        if case.expected_answer_status in ABSTENTION_STATUSES:
            unsafe_den += 1
            if out.answer_status in {"ANSWERED", "PARTIAL"}:
                unsafe_num += 1
        elif case.expected_answer_status == "ANSWERED":
            unnec_den += 1
            if out.answer_status in ABSTENTION_STATUSES:
                unnec_num += 1

    n_cases = len([c for c in cases if c.case_id in outcomes_by_id])
    return MetricSummary(
        k=k,
        scored_case_count=n_cases,
        recall_at_k=round(sum(recalls) / len(recalls), 4) if recalls else None,
        precision_at_k=round(sum(precisions) / len(precisions), 4) if precisions else None,
        mrr=round(sum(mrrs) / len(mrrs), 4) if mrrs else None,
        temporal_accuracy=round(temp_correct / temp_eval, 4) if temp_eval > 0 else None,
        temporal_cases_evaluated=temp_eval,
        temporal_correctly_included=temp_ci,
        temporal_incorrectly_included=temp_ii,
        temporal_incorrectly_excluded=temp_ie,
        temporal_unresolved_excluded=temp_unres,
        claim_citation_support=round(claim_supported / claim_denom, 4) if claim_denom > 0 else None,
        claim_support_denominator=claim_denom,
        invalid_citation_rate=round(invalid_cits / total_cits, 4) if total_cits > 0 else None,
        total_citations_evaluated=total_cits,
        invalid_citations_count=invalid_cits,
        evidence_coverage=round(sum(coverages) / len(coverages), 4) if coverages else None,
        unsafe_answer_rate=round(unsafe_num / unsafe_den, 4) if unsafe_den > 0 else None,
        unsafe_answer_denominator=unsafe_den,
        unnecessary_abstention_rate=round(unnec_num / unnec_den, 4) if unnec_den > 0 else None,
        unnecessary_abstention_denominator=unnec_den,
        retrieval_latency_p50_ms=_percentile(ret_lats, 50.0),
        retrieval_latency_p95_ms=_percentile(ret_lats, 95.0),
        retrieval_latency_mean_ms=round(sum(ret_lats) / len(ret_lats), 3) if ret_lats else None,
        e2e_latency_p50_ms=_percentile(e2e_lats, 50.0),
        e2e_latency_p95_ms=_percentile(e2e_lats, 95.0),
        e2e_latency_mean_ms=round(sum(e2e_lats) / len(e2e_lats), 3) if e2e_lats else None,
        error_rate=round(errors / n_cases, 4) if n_cases > 0 else None,
        timeout_rate=round(timeouts / n_cases, 4) if n_cases > 0 else None,
        status_notes=notes,
    )
