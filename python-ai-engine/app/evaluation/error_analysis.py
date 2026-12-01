"""
app/evaluation/error_analysis.py

Categorizes Retrieval, Temporal, Grounding, and Latency errors with affected case IDs
and traces. Never invents causes; uses CAUSE_UNKNOWN when trace evidence is insufficient.
"""

from __future__ import annotations

from typing import Any, Sequence

from pydantic import BaseModel, Field

from app.evaluation.dataset import EvaluationCase
from app.evaluation.metrics import CaseExecutionOutcome


class CategorizedError(BaseModel):
    domain: str  # "retrieval" | "temporal" | "grounding" | "latency"
    category: str
    case_id: str
    detail: str
    trace_excerpt: dict[str, Any] = Field(default_factory=dict)


class ErrorAnalysisReport(BaseModel):
    retrieval_errors: list[CategorizedError] = Field(default_factory=list)
    temporal_errors: list[CategorizedError] = Field(default_factory=list)
    grounding_errors: list[CategorizedError] = Field(default_factory=list)
    latency_errors: list[CategorizedError] = Field(default_factory=list)


def analyze_errors(
    cases: Sequence[EvaluationCase],
    outcomes_by_id: dict[str, CaseExecutionOutcome],
    k: int = 5,
    slow_threshold_ms: float = 5000.0,
) -> ErrorAnalysisReport:
    ret_errs: list[CategorizedError] = []
    temp_errs: list[CategorizedError] = []
    grd_errs: list[CategorizedError] = []
    lat_errs: list[CategorizedError] = []

    for case in cases:
        out = outcomes_by_id.get(case.case_id)
        if out is None:
            continue
        trace = out.trace or {}

        # Retrieval errors
        if case.expected_evidence_ids:
            missing = [eid for eid in case.expected_evidence_ids if eid not in out.retrieved_evidence_ids]
            if missing:
                ret_errs.append(CategorizedError(
                    domain="retrieval",
                    category="expected_evidence_not_retrieved",
                    case_id=case.case_id,
                    detail=f"Missing expected evidence IDs: {missing}",
                    trace_excerpt={"retrieved_ids": out.retrieved_evidence_ids},
                ))
            else:
                outside_k = [eid for eid in case.expected_evidence_ids if eid not in out.retrieved_evidence_ids[:k]]
                if outside_k:
                    ret_errs.append(CategorizedError(
                        domain="retrieval",
                        category="relevant_evidence_ranked_too_low",
                        case_id=case.case_id,
                        detail=f"Expected evidence ranked below top-{k}: {outside_k}",
                    ))
            if len(out.retrieved_evidence_ids) != len(set(out.retrieved_evidence_ids)):
                ret_errs.append(CategorizedError(
                    domain="retrieval",
                    category="duplicate_evidence",
                    case_id=case.case_id,
                    detail="Duplicate chunk IDs returned in retrieved_evidence_ids.",
                ))

        # Temporal errors
        if case.expected_provision_version_ids and not out.temporal_unresolved:
            exp_v = set(case.expected_provision_version_ids)
            sel_v = set(out.selected_provision_version_ids)
            if sel_v - exp_v:
                temp_errs.append(CategorizedError(
                    domain="temporal",
                    category="inapplicable_version_included",
                    case_id=case.case_id,
                    detail=f"Inapplicable version(s) included: {sorted(sel_v - exp_v)}",
                ))
            if exp_v - sel_v:
                temp_errs.append(CategorizedError(
                    domain="temporal",
                    category="applicable_version_excluded",
                    case_id=case.case_id,
                    detail=f"Applicable version(s) excluded: {sorted(exp_v - sel_v)}",
                ))

        # Grounding errors
        if out.invalid_citations > 0:
            grd_errs.append(CategorizedError(
                domain="grounding",
                category="invalid_citation_or_reference",
                case_id=case.case_id,
                detail=f"{out.invalid_citations} invalid citation(s): {out.invalid_citation_categories}",
            ))
        if out.answer_status != case.expected_answer_status:
            cause = "incorrect_answer_status"
            grd_errs.append(CategorizedError(
                domain="grounding",
                category=cause,
                case_id=case.case_id,
                detail=(
                    f"Expected status {case.expected_answer_status}, got {out.answer_status}"
                    + ("" if trace else " (CAUSE_UNKNOWN: no trace recorded)")
                ),
            ))

        # Latency errors
        if out.timed_out or (out.end_to_end_latency_ms is not None and out.end_to_end_latency_ms > slow_threshold_ms):
            lat_errs.append(CategorizedError(
                domain="latency",
                category="slow_end_to_end_or_timeout",
                case_id=case.case_id,
                detail=f"timed_out={out.timed_out}, e2e_ms={out.end_to_end_latency_ms}",
            ))

    return ErrorAnalysisReport(
        retrieval_errors=ret_errs,
        temporal_errors=temp_errs,
        grounding_errors=grd_errs,
        latency_errors=lat_errs,
    )
