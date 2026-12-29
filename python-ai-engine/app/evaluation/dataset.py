"""
app/evaluation/dataset.py

Strict Phase 10 evaluation dataset schema, review-status enforcement,
corpus-release / provision-version validation, and held-out test protection.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional, Sequence

from pydantic import BaseModel, Field, model_validator

ReviewStatus = Literal["DRAFT", "PENDING_REVIEW", "APPROVED", "UNRESOLVED"]
AnswerStatus = Literal[
    "ANSWERED",
    "PARTIAL",
    "NEEDS_FACTS",
    "CONFLICT",
    "INSUFFICIENT_EVIDENCE",
    "OUT_OF_SCOPE",
    "TEMPORAL_UNCERTAIN",
    "TEMPORAL_NON_APPLICABLE",
]


class AuthoritativeCitationSpec(BaseModel):
    instrument_title: str = Field(..., min_length=1)
    provision_ref: str = Field(..., min_length=1)
    source_document: str = Field(..., min_length=1)
    page_or_paragraph: Optional[str] = None
    official_source_url: Optional[str] = None
    relevant_version: Optional[str] = None
    effective_date: Optional[str] = None
    verification_date: Optional[str] = None


class EvaluationCase(BaseModel):
    case_id: str = Field(..., min_length=1)
    question: str = Field(..., min_length=1)
    category: Literal[
        "ordinary",
        "exact_lookup",
        "temporal",
        "linked_provision",
        "insufficient_evidence",
        "clarification_needed",
        "amendment_repeal_transition",
        "conflict",
    ]
    leakage_group: str = Field(..., min_length=1)
    date_facts: dict[str, str] = Field(default_factory=dict)
    date_roles: list[str] = Field(default_factory=list)
    expected_instruments: list[str] = Field(default_factory=list)
    expected_provisions: list[str] = Field(default_factory=list)
    expected_provision_version_ids: list[str] = Field(default_factory=list)
    required_linked_provisions: list[str] = Field(default_factory=list)
    expected_evidence_ids: list[str] = Field(default_factory=list)
    expected_answer_status: AnswerStatus
    required_clarification: Optional[str] = None
    expected_citations: list[AuthoritativeCitationSpec] = Field(default_factory=list)
    expected_claim_support: Optional[list[bool]] = None
    reviewer_notes: str = Field(..., min_length=1)
    authoritative_sources: list[AuthoritativeCitationSpec] = Field(default_factory=list)
    review_status: ReviewStatus
    reviewer_id: Optional[str] = None
    review_timestamp: Optional[str] = None
    unresolved_reason: Optional[str] = None
    dataset_version: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_ground_truth_integrity(self) -> "EvaluationCase":
        if self.review_status == "APPROVED":
            if not self.reviewer_id or not self.reviewer_id.strip():
                raise ValueError(f"Case '{self.case_id}' is APPROVED without reviewer_id")
            if not self.review_timestamp or not self.review_timestamp.strip():
                raise ValueError(f"Case '{self.case_id}' is APPROVED without review_timestamp")
            if self.expected_answer_status not in {"INSUFFICIENT_EVIDENCE", "NEEDS_FACTS", "OUT_OF_SCOPE"}:
                if not self.authoritative_sources:
                    raise ValueError(
                        f"Case '{self.case_id}' is APPROVED without authoritative_sources"
                    )
        return self


class EvaluationDataset(BaseModel):
    dataset_name: str = Field(..., min_length=1)
    dataset_version: str = Field(..., min_length=1)
    corpus_release_id: str = Field(..., min_length=1)
    is_synthetic_fixture: bool = False
    cases: list[EvaluationCase] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_ids_and_versions(self) -> "EvaluationDataset":
        seen: set[str] = set()
        for case in self.cases:
            if case.case_id in seen:
                raise ValueError(f"Duplicate case_id detected: '{case.case_id}'")
            seen.add(case.case_id)
            if case.dataset_version != self.dataset_version:
                raise ValueError(
                    f"Case '{case.case_id}' has dataset_version '{case.dataset_version}' "
                    f"!= dataset '{self.dataset_version}'"
                )
        return self


def load_dataset(
    path: str | Path,
    allowed_corpus_releases: Optional[Sequence[str]] = None,
    allowed_provision_version_ids: Optional[Sequence[str]] = None,
) -> EvaluationDataset:
    """Load and strictly validate an evaluation dataset JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    dataset = EvaluationDataset.model_validate(raw)

    if allowed_corpus_releases is not None and dataset.corpus_release_id not in set(allowed_corpus_releases):
        raise ValueError(
            f"Unknown corpus_release_id '{dataset.corpus_release_id}' not in allowed releases"
        )

    if allowed_provision_version_ids is not None:
        allowed_vers = set(allowed_provision_version_ids)
        for case in dataset.cases:
            for vid in case.expected_provision_version_ids:
                if vid not in allowed_vers:
                    raise ValueError(
                        f"Case '{case.case_id}' references invalid provision_version_id '{vid}'"
                    )

    return dataset


def filter_scored_cases(dataset: EvaluationDataset) -> tuple[list[EvaluationCase], list[dict[str, str]]]:
    """
    Strictly allow only APPROVED cases in scored evaluation runs.
    DRAFT, PENDING_REVIEW, and UNRESOLVED cases are excluded and logged.
    """
    approved: list[EvaluationCase] = []
    excluded: list[dict[str, str]] = []
    for case in dataset.cases:
        if case.review_status == "APPROVED":
            approved.append(case)
        else:
            excluded.append({
                "case_id": case.case_id,
                "review_status": case.review_status,
                "reason": case.unresolved_reason or f"Excluded because review_status={case.review_status}",
            })
    return approved, excluded
