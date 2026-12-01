"""
app/models/rag_contracts.py

Phase 5 request, evidence, context, and structured RAG response contracts.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class BasicRagRequest(BaseModel):
    """Natural-language legal research query request for Phase 5/6 RAG."""

    model_config = ConfigDict(str_strip_whitespace=True)

    query_id: Optional[str] = None
    query: str = Field(..., min_length=1, max_length=2000)
    corpus_release_id: str = Field(..., min_length=1)
    eligible_provision_version_ids: Optional[list[str]] = None
    top_k: Optional[int] = Field(default=None, ge=1, le=50)
    min_score: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    filters: Optional[dict[str, Any]] = None
    retrieval_mode: Optional[Literal["semantic_only", "hybrid"]] = None
    enable_relation_expansion: Optional[bool] = None


class RetrievedChunkEvidence(BaseModel):
    """Retrieved legal chunk evidence with Qdrant score and preserved provenance."""

    chunk_id: str
    point_id: str
    score: float
    instrument_id: Optional[str] = None
    provision_id: Optional[str] = None
    provision_version_id: Optional[str] = None
    document_id: Optional[str] = None
    corpus_release_id: Optional[str] = None
    section_number: Optional[str] = None
    heading: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    legal_status: Optional[str] = None
    text: str = ""
    text_resolved: bool = False
    semantic_rank: Optional[int] = None
    semantic_score: Optional[float] = None
    full_text_rank: Optional[int] = None
    full_text_score: Optional[float] = None
    rrf_score: Optional[float] = None
    exact_identifier_match: bool = False
    matched_identifier: Optional[str] = None
    initial_rank: Optional[int] = None
    final_rank: Optional[int] = None
    expansion_depth: int = 0
    relation_type: Optional[str] = None
    relation_id: Optional[str] = None
    source_provision_id: Optional[str] = None
    retrieval_origins: list[str] = Field(default_factory=list)
    retrieval_reason: Optional[str] = None


class BuiltContext(BaseModel):
    """Token-budgeted legal evidence context built from retrieved chunks."""

    context_text: str
    included_chunks: list[RetrievedChunkEvidence] = Field(default_factory=list)
    included_chunk_ids: list[str] = Field(default_factory=list)
    excluded_for_budget_ids: list[str] = Field(default_factory=list)
    duplicate_skipped_ids: list[str] = Field(default_factory=list)
    estimated_tokens: int = 0
    token_budget: int = 0
    context_overflow: bool = False


class QuotationReference(BaseModel):
    """Exact quotation reference validated against authoritative stored evidence text."""

    evidence_id: str
    quoted_text: str
    start_offset: Optional[int] = None
    end_offset: Optional[int] = None
    quotation_validation_status: Literal[
        "VALID",
        "INVALID_QUOTATION",
        "INVALID_EVIDENCE_REFERENCE",
        "OFFSET_MISMATCH",
    ]
    validation_reason: Optional[str] = None


class CitationReference(BaseModel):
    """Citation metadata resolved from authoritative stored chunk/provision metadata."""

    evidence_id: str
    instrument_name: Optional[str] = None
    instrument_type: Optional[str] = None
    section_number: Optional[str] = None
    provision_title: Optional[str] = None
    provision_version_id: Optional[str] = None
    document_id: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    official_source_url: Optional[str] = None
    corpus_release_id: Optional[str] = None


class RagClaim(BaseModel):
    """Single structured legal research claim with layered validation metadata."""

    claim_id: Optional[str] = None
    statement: str
    evidence_ids: list[str] = Field(default_factory=list)
    unverified_evidence_ids: list[str] = Field(default_factory=list)
    confidence: Optional[float] = None
    validation_status: Literal[
        "VALIDATED",
        "PARTIALLY_SUPPORTED",
        "UNSUPPORTED",
        "INVALID_EVIDENCE_REFERENCE",
        "INVALID_QUOTATION",
        "TEMPORALLY_INELIGIBLE",
        "CONTRADICTED",
        "REQUIRES_REVIEW",
    ] = "VALIDATED"
    validation_reasons: list[str] = Field(default_factory=list)
    support_classification: Literal[
        "SUPPORTED",
        "PARTIALLY_SUPPORTED",
        "NOT_SUPPORTED",
        "CONTRADICTED",
        "UNCERTAIN",
    ] = "UNCERTAIN"
    citation_references: list[CitationReference] = Field(default_factory=list)
    quotation_references: list[QuotationReference] = Field(default_factory=list)
    missing_required_provisions: list[str] = Field(default_factory=list)


class ValidationSummary(BaseModel):
    """Aggregate Phase 9 validation summary for auditability and status precedence."""

    total_claims: int = 0
    validated_claims: int = 0
    partially_supported_claims: int = 0
    unsupported_claims: int = 0
    invalid_reference_claims: int = 0
    invalid_quotation_claims: int = 0
    contradicted_claims: int = 0
    requires_review_claims: int = 0
    total_quotations: int = 0
    valid_quotations: int = 0
    invalid_quotations: int = 0
    rejected_evidence_ids: list[str] = Field(default_factory=list)
    missing_required_provisions: list[str] = Field(default_factory=list)
    answer_withheld_policy_enabled: bool = False
    support_assessment_method: str = (
        "deterministic_layer_a_plus_probabilistic_lexical_overlap_not_legal_entailment"
    )
    notes: list[str] = Field(default_factory=list)


class ConflictPair(BaseModel):
    """Structured representation of two incompatible legal claims backed by evidence."""

    claim_a: str = Field(..., min_length=1)
    evidence_ids_a: list[str] = Field(..., min_length=1)
    claim_b: str = Field(..., min_length=1)
    evidence_ids_b: list[str] = Field(..., min_length=1)
    conflict_type: Literal[
        "DIRECT_CONTRADICTION",
        "INCOMPATIBLE_OBLIGATION",
        "INCOMPATIBLE_OUTCOME",
    ]
    same_legal_context: bool
    conflict_reason: str = Field(..., min_length=1)


class UncertaintyInfo(BaseModel):
    """Explicit uncertainty, missing-information, and citation-validation details."""

    insufficient_evidence: bool = False
    missing_information: list[str] = Field(default_factory=list)
    rejected_evidence_ids: list[str] = Field(default_factory=list)
    conflicts: list[ConflictPair] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class RetrievalMetadata(BaseModel):
    """Operational metadata about semantic retrieval, context budgeting, and generation."""

    top_k: int
    min_score: float
    retrieved_count: int = 0
    filtered_count: int = 0
    context_chunk_ids: list[str] = Field(default_factory=list)
    excluded_for_budget_ids: list[str] = Field(default_factory=list)
    unhydrated_chunk_ids: list[str] = Field(default_factory=list)
    estimated_context_tokens: int = 0
    context_overflow: bool = False
    provider: Optional[str] = None
    model_name: Optional[str] = None
    corpus_release_id: Optional[str] = None
    retrieval_mode: Optional[str] = None
    rrf_k: Optional[int] = None
    max_relation_expansions: Optional[int] = None
    partial_failures: list[str] = Field(default_factory=list)
    retrieval_trace: Optional[dict[str, Any]] = None


class BasicRagResponse(BaseModel):
    """Structured Phase 5/6 RAG response with validated evidence references."""

    query_id: Optional[str] = None
    query: str
    status: Literal[
        "ANSWERED",
        "INSUFFICIENT_EVIDENCE",
        "PARTIAL_EVIDENCE",
        "NEEDS_FACTS",
        "CONFLICT",
        "OUT_OF_SCOPE",
        "ANSWER_WITHHELD",
        "FAILED",
    ]
    answer_summary: str
    disclaimer: str = (
        "This is a legal research summary grounded in retrieved materials and does not "
        "constitute legal advice. Temporal legal-version applicability is not yet "
        "automatically enforced in Phase 5."
    )
    claims: list[RagClaim] = Field(default_factory=list)
    citations: list[CitationReference] = Field(default_factory=list)
    validation_summary: Optional[ValidationSummary] = None
    uncertainty: UncertaintyInfo = Field(default_factory=UncertaintyInfo)
    retrieval_metadata: RetrievalMetadata
    evidence: list[RetrievedChunkEvidence] = Field(default_factory=list)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
