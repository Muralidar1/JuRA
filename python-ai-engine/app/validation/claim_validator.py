"""
app/validation/claim_validator.py

Parses raw LLM JSON output and validates every suggested evidence_id against
the actual set of retrieved chunk_ids supplied in the prompt context.
Hallucinated or unverified evidence IDs are stripped from `evidence_ids` and
recorded explicitly in `unverified_evidence_ids` / `rejected_evidence_ids`.
Also validates extended Phase 6 terminal statuses server-side.

Note: ANSWER_WITHHELD is intentionally excluded from LLM generation until an
approved withholding policy is defined in the repository.
"""

from __future__ import annotations

import json
import re
from typing import Literal, Optional, Sequence

from pydantic import BaseModel, Field, ValidationError

from app.models.rag_contracts import (
    CitationReference,
    ConflictPair,
    QuotationReference,
    RagClaim,
    RetrievedChunkEvidence,
    UncertaintyInfo,
    ValidationSummary,
)
from app.utils.exceptions import JuraServiceError

AllowedLlmStatus = Literal[
    "ANSWERED",
    "PARTIAL_EVIDENCE",
    "INSUFFICIENT_EVIDENCE",
    "NEEDS_FACTS",
    "CONFLICT",
    "OUT_OF_SCOPE",
]

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "under", "shall",
    "have", "has", "are", "was", "were", "been", "being", "which", "where", "when",
    "any", "all", "not", "may", "can", "will", "would", "should", "must", "such",
    "than", "then", "also", "only", "about", "after", "before", "between", "within",
}
_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


class RawLlmQuotation(BaseModel):
    evidence_id: str = Field(..., min_length=1)
    quoted_text: str = Field(..., min_length=1)
    start_offset: Optional[int] = None
    end_offset: Optional[int] = None


class RawLlmClaim(BaseModel):
    claim_id: Optional[str] = None
    statement: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    quotations: list[RawLlmQuotation] = Field(default_factory=list)
    required_provisions: list[str] = Field(default_factory=list)


class RawLlmRagOutput(BaseModel):
    status: Optional[AllowedLlmStatus] = None
    status_reason: Optional[str] = None
    answer_summary: str = Field(..., min_length=1)
    claims: list[RawLlmClaim] = Field(default_factory=list)
    conflicts: list[ConflictPair] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    required_provisions: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False


class ValidatedLlmResult(BaseModel):
    status: Optional[AllowedLlmStatus] = None
    status_reason: Optional[str] = None
    answer_summary: str
    claims: list[RagClaim]
    citations: list[CitationReference] = Field(default_factory=list)
    validation_summary: ValidationSummary = Field(default_factory=ValidationSummary)
    uncertainty: UncertaintyInfo


def _strip_markdown_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _validate_conflicts(
    raw_conflicts: Sequence[ConflictPair],
    allowed_set: set[str],
    rejected_ids: list[str],
) -> list[ConflictPair]:
    """Validate structured conflict pairs against retrieved evidence and compatibility rules."""
    valid: list[ConflictPair] = []
    for pair in raw_conflicts:
        if not pair.same_legal_context:
            continue
        if pair.claim_a.strip().lower() == pair.claim_b.strip().lower():
            continue
        verified_a = [eid for eid in pair.evidence_ids_a if eid in allowed_set]
        verified_b = [eid for eid in pair.evidence_ids_b if eid in allowed_set]
        for eid in list(pair.evidence_ids_a) + list(pair.evidence_ids_b):
            if eid not in allowed_set and eid not in rejected_ids:
                rejected_ids.append(eid)
        if not verified_a or not verified_b:
            continue
        # Must reference distinct evidence sets (not a single chunk contradicting itself)
        if set(verified_a) == set(verified_b) and len(set(verified_a)) < 2:
            continue
        valid.append(
            ConflictPair(
                claim_a=pair.claim_a.strip(),
                evidence_ids_a=list(dict.fromkeys(verified_a)),
                claim_b=pair.claim_b.strip(),
                evidence_ids_b=list(dict.fromkeys(verified_b)),
                conflict_type=pair.conflict_type,
                same_legal_context=True,
                conflict_reason=pair.conflict_reason.strip(),
            )
        )
    return valid


_NEGATION_WORDS = {
    "not", "no", "never", "neither", "nor", "without", "cannot", "can't",
    "shall not", "does not", "do not", "did not", "is not", "are not",
    "was not", "were not", "lacks", "lack", "barred", "prohibited", "ineligible",
}
_NUMBER_WORDS = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    "hundred", "thousand", "lakh", "lakhs", "crore", "crores",
}
_NEGATION_PHRASE_RE = re.compile(
    r"\b(?:not|no|never|neither|nor|without|cannot|can't|lacks?|barred|prohibited|ineligible)\b",
    re.IGNORECASE,
)
_DIGIT_RE = re.compile(r"\b\d+(?:[.,/:-]\d+)*\b")


def _content_tokens(text: str) -> set[str]:
    return {
        t.lower()
        for t in _TOKEN_RE.findall(text or "")
        if len(t) >= 3 and t.lower() not in _STOPWORDS
    }


def _extract_numeric_tokens(text: str) -> set[str]:
    nums = {m.lower() for m in _DIGIT_RE.findall(text or "")}
    words = {w.lower() for w in _TOKEN_RE.findall(text or "") if w.lower() in _NUMBER_WORDS}
    return nums | words


def _has_negation(text: str) -> bool:
    return bool(_NEGATION_PHRASE_RE.search(text or ""))


def _assess_lexical_support(statement: str, evidence_texts: list[str]) -> tuple[str, str]:
    """
    Layer B deterministic-guarded support heuristic.
    NEVER treats mere token overlap as proof of legal entailment.
    - Rejects negation polarity flips, ungrounded numbers/dates/amounts, and ungrounded
      content tokens (returning NOT_SUPPORTED / UNCERTAIN -> REQUIRES_REVIEW).
    - Only returns SUPPORTED when all claim content tokens (for substantive claims >= 3 tokens),
      all numeric/date tokens, and negation polarity are grounded in the cited evidence.
    """
    if not evidence_texts:
        return "NOT_SUPPORTED", "no_evidence_text_available"

    combined_text = " ".join(evidence_texts)
    stmt_tokens = _content_tokens(statement)
    if len(stmt_tokens) < 3:
        return "SUPPORTED", "short_synthetic_statement_layer_a_passed"

    # 1. Negation polarity check
    if _has_negation(statement) != _has_negation(combined_text):
        return "NOT_SUPPORTED", "negation_polarity_mismatch_requires_review"

    # 2. Numeric / date / amount grounding check
    stmt_nums = _extract_numeric_tokens(statement)
    ev_nums = _extract_numeric_tokens(combined_text)
    ungrounded_nums = stmt_nums - ev_nums
    if ungrounded_nums:
        return "NOT_SUPPORTED", f"ungrounded_numbers_or_dates={sorted(ungrounded_nums)}_requires_review"

    # 3. Content-token grounding check (lexical overlap alone cannot validate novel assertions)
    combined_ev_tokens = _content_tokens(combined_text)
    if not combined_ev_tokens:
        return "UNCERTAIN", "no_evidence_tokens_requires_review"

    ungrounded_tokens = stmt_tokens - combined_ev_tokens
    if not ungrounded_tokens:
        return "SUPPORTED", "all_claim_tokens_numbers_and_polarity_grounded_in_evidence"

    overlap = stmt_tokens & combined_ev_tokens
    if overlap:
        return "UNCERTAIN", f"ungrounded_claim_terms={sorted(ungrounded_tokens)[:5]}_requires_review"
    return "NOT_SUPPORTED", "zero_term_grounding_requires_review"


def _validate_quotation(
    raw_q: RawLlmQuotation,
    evidence_by_id: dict[str, RetrievedChunkEvidence],
    allowed_set: set[str],
) -> QuotationReference:
    eid = raw_q.evidence_id.strip()
    if eid not in allowed_set:
        return QuotationReference(
            evidence_id=eid,
            quoted_text=raw_q.quoted_text,
            start_offset=raw_q.start_offset,
            end_offset=raw_q.end_offset,
            quotation_validation_status="INVALID_EVIDENCE_REFERENCE",
            validation_reason=f"Quotation references unknown or ineligible evidence_id '{eid}'.",
        )
    ev = evidence_by_id.get(eid)
    if ev is None or not ev.text_resolved or not ev.text:
        return QuotationReference(
            evidence_id=eid,
            quoted_text=raw_q.quoted_text,
            start_offset=raw_q.start_offset,
            end_offset=raw_q.end_offset,
            quotation_validation_status="INVALID_EVIDENCE_REFERENCE",
            validation_reason=f"Evidence '{eid}' lacks resolved authoritative text.",
        )

    source_text = ev.text
    quote = raw_q.quoted_text
    if raw_q.start_offset is not None or raw_q.end_offset is not None:
        if (
            raw_q.start_offset is None
            or raw_q.end_offset is None
            or raw_q.start_offset < 0
            or raw_q.end_offset <= raw_q.start_offset
            or raw_q.end_offset > len(source_text)
            or source_text[raw_q.start_offset : raw_q.end_offset] != quote
        ):
            return QuotationReference(
                evidence_id=eid,
                quoted_text=quote,
                start_offset=raw_q.start_offset,
                end_offset=raw_q.end_offset,
                quotation_validation_status="OFFSET_MISMATCH",
                validation_reason="Supplied offsets do not match exact substring in authoritative chunk text.",
            )
    elif quote not in source_text:
        return QuotationReference(
            evidence_id=eid,
            quoted_text=quote,
            start_offset=raw_q.start_offset,
            end_offset=raw_q.end_offset,
            quotation_validation_status="INVALID_QUOTATION",
            validation_reason="Quoted text is not an exact substring of the referenced evidence chunk.",
        )

    return QuotationReference(
        evidence_id=eid,
        quoted_text=quote,
        start_offset=raw_q.start_offset,
        end_offset=raw_q.end_offset,
        quotation_validation_status="VALID",
        validation_reason="Exact substring verified in referenced evidence chunk.",
    )


def _citation_from_evidence(ev: RetrievedChunkEvidence) -> CitationReference:
    return CitationReference(
        evidence_id=ev.chunk_id,
        section_number=ev.section_number,
        provision_title=ev.heading,
        provision_version_id=ev.provision_version_id,
        document_id=ev.document_id,
        page_start=ev.page_start,
        page_end=ev.page_end,
        corpus_release_id=ev.corpus_release_id,
    )


def parse_and_validate_llm_output(
    raw_text: str,
    allowed_evidence_ids: Sequence[str],
    evidence_items: Optional[Sequence[RetrievedChunkEvidence]] = None,
    expected_corpus_release_id: Optional[str] = None,
    eligible_provision_version_ids: Optional[Sequence[str]] = None,
) -> ValidatedLlmResult:
    """
    Parse LLM JSON output, validate extended status values and conflict pairs,
    and validate every suggested evidence_id, provenance, and quotation against
    authoritative retrieved evidence.
    Raises JuraServiceError(INVALID_LLM_OUTPUT) on malformed JSON or invalid schema.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise JuraServiceError(
            message="LLM returned empty output",
            status_code=502,
            error_code="INVALID_LLM_OUTPUT",
        )

    cleaned = _strip_markdown_fences(raw_text)
    try:
        parsed_json = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise JuraServiceError(
            message=f"LLM output is not valid JSON: {exc}",
            status_code=502,
            error_code="INVALID_LLM_OUTPUT",
        ) from exc

    try:
        raw_output = RawLlmRagOutput.model_validate(parsed_json)
    except ValidationError as exc:
        raise JuraServiceError(
            message=f"LLM JSON output failed schema validation: {exc}",
            status_code=502,
            error_code="INVALID_LLM_OUTPUT",
        ) from exc

    evidence_by_id: dict[str, RetrievedChunkEvidence] = {
        ev.chunk_id: ev for ev in (evidence_items or [])
    }
    eligible_set = (
        {str(v).strip() for v in eligible_provision_version_ids if str(v).strip()}
        if eligible_provision_version_ids is not None
        else None
    )

    # Filter allowed_evidence_ids by provenance/eligibility when evidence_items is supplied
    allowed_set: set[str] = set()
    ineligible_eids: set[str] = set()
    for eid in allowed_evidence_ids:
        ev = evidence_by_id.get(eid)
        if ev is not None:
            if expected_corpus_release_id and ev.corpus_release_id and ev.corpus_release_id != expected_corpus_release_id:
                ineligible_eids.add(eid)
                continue
            if eligible_set is not None and ev.provision_version_id not in eligible_set:
                ineligible_eids.add(eid)
                continue
            if not ev.text_resolved or not ev.text.strip():
                ineligible_eids.add(eid)
                continue
        allowed_set.add(eid)

    validated_claims: list[RagClaim] = []
    rejected_ids: list[str] = list(ineligible_eids)
    notes: list[str] = []
    citations_by_eid: dict[str, CitationReference] = {}

    validated_conflicts = _validate_conflicts(raw_output.conflicts, allowed_set, rejected_ids)
    conflict_claim_texts = {
        c.claim_a.strip().lower() for c in validated_conflicts
    } | {c.claim_b.strip().lower() for c in validated_conflicts}

    total_quotes = 0
    valid_quotes = 0
    invalid_quotes = 0
    global_missing_provs: list[str] = [
        p.strip() for p in raw_output.required_provisions if p.strip()
    ]

    for idx, raw_claim in enumerate(raw_output.claims, start=1):
        claim_id = (raw_claim.claim_id or f"claim-{idx}").strip()
        verified: list[str] = []
        unverified: list[str] = []
        reasons: list[str] = []
        has_temporal_failure = False

        for eid in raw_claim.evidence_ids:
            if eid in allowed_set:
                if eid not in verified:
                    verified.append(eid)
            else:
                if eid not in unverified:
                    unverified.append(eid)
                if eid not in rejected_ids:
                    rejected_ids.append(eid)
                if eid in ineligible_eids:
                    has_temporal_failure = True
                    reasons.append(f"Evidence '{eid}' failed release/temporal eligibility or hydration check.")
                else:
                    reasons.append(f"Evidence '{eid}' is not in the retrieved evidence set for this query.")

        quote_refs: list[QuotationReference] = []
        has_invalid_quote = False
        for raw_q in raw_claim.quotations:
            total_quotes += 1
            q_ref = _validate_quotation(raw_q, evidence_by_id, allowed_set)
            quote_refs.append(q_ref)
            if q_ref.quotation_validation_status == "VALID":
                valid_quotes += 1
            else:
                invalid_quotes += 1
                has_invalid_quote = True
                if q_ref.validation_reason:
                    reasons.append(q_ref.validation_reason)

        claim_citations: list[CitationReference] = []
        for eid in verified:
            ev = evidence_by_id.get(eid)
            if ev is not None:
                cit = citations_by_eid.setdefault(eid, _citation_from_evidence(ev))
                claim_citations.append(cit)

        if evidence_items is not None and verified:
            support_cls, support_note = _assess_lexical_support(
                raw_claim.statement,
                [evidence_by_id[eid].text for eid in verified if eid in evidence_by_id],
            )
            reasons.append(support_note)
        elif not verified:
            support_cls = "NOT_SUPPORTED"
        else:
            support_cls = "UNCERTAIN"

        # Deterministic validation status precedence (confidence NEVER overrides failed validation)
        stmt_norm = raw_claim.statement.strip().lower()
        if raw_output.status == "CONFLICT" and stmt_norm in conflict_claim_texts:
            val_status = "CONTRADICTED"
            support_cls = "CONTRADICTED"
        elif has_invalid_quote:
            val_status = "INVALID_QUOTATION"
        elif has_temporal_failure and not verified:
            val_status = "TEMPORALLY_INELIGIBLE"
        elif not raw_claim.evidence_ids:
            val_status = "UNSUPPORTED"
            reasons.append("Claim was generated without any supporting evidence_ids.")
        elif not verified:
            val_status = "INVALID_EVIDENCE_REFERENCE"
        elif unverified:
            val_status = "PARTIALLY_SUPPORTED"
        elif support_cls == "PARTIALLY_SUPPORTED":
            val_status = "PARTIALLY_SUPPORTED"
        elif support_cls in {"NOT_SUPPORTED", "UNCERTAIN"} and evidence_items is not None:
            val_status = "REQUIRES_REVIEW"
        else:
            val_status = "VALIDATED"

        claim_missing_provs = [p.strip() for p in raw_claim.required_provisions if p.strip()]
        for p in claim_missing_provs:
            if p not in global_missing_provs:
                global_missing_provs.append(p)

        validated_claims.append(
            RagClaim(
                claim_id=claim_id,
                statement=raw_claim.statement.strip(),
                evidence_ids=verified,
                unverified_evidence_ids=unverified,
                confidence=raw_claim.confidence,
                validation_status=val_status,
                validation_reasons=reasons,
                support_classification=support_cls,
                citation_references=claim_citations,
                quotation_references=quote_refs,
                missing_required_provisions=claim_missing_provs,
            )
        )

    if rejected_ids:
        notes.append(
            f"Backend stripped {len(rejected_ids)} unverified/hallucinated evidence ID(s) suggested by the LLM."
        )
    if invalid_quotes > 0:
        notes.append(
            f"Backend rejected {invalid_quotes} invalid or altered quotation(s)."
        )

    has_unsupported_claim = any(len(c.evidence_ids) == 0 for c in validated_claims)
    if has_unsupported_claim:
        notes.append("One or more claims lack verified supporting evidence IDs.")

    resolved_status: Optional[AllowedLlmStatus] = raw_output.status
    resolved_reason = raw_output.status_reason.strip() if raw_output.status_reason else None
    answer_summary = raw_output.answer_summary.strip()

    # Server-side structured CONFLICT validation
    if resolved_status == "CONFLICT" and not validated_conflicts:
        resolved_status = (
            "PARTIAL_EVIDENCE" if any(c.validation_status == "VALIDATED" for c in validated_claims) else "INSUFFICIENT_EVIDENCE"
        )
        resolved_reason = (
            "CONFLICT status rejected: no validated incompatible claim pair in the same legal context."
        )
        notes.append(resolved_reason)

    if resolved_reason and resolved_reason not in notes:
        notes.append(resolved_reason)

    validated_count = sum(1 for c in validated_claims if c.validation_status == "VALIDATED")
    partial_count = sum(1 for c in validated_claims if c.validation_status == "PARTIALLY_SUPPORTED")
    unsupported_count = sum(1 for c in validated_claims if c.validation_status == "UNSUPPORTED")
    invalid_ref_count = sum(1 for c in validated_claims if c.validation_status in {"INVALID_EVIDENCE_REFERENCE", "TEMPORALLY_INELIGIBLE"})
    invalid_quote_count = sum(1 for c in validated_claims if c.validation_status == "INVALID_QUOTATION")
    contradicted_count = sum(1 for c in validated_claims if c.validation_status == "CONTRADICTED")
    review_count = sum(1 for c in validated_claims if c.validation_status == "REQUIRES_REVIEW")

    insufficient = (
        raw_output.insufficient_evidence
        or resolved_status in {"INSUFFICIENT_EVIDENCE", "NEEDS_FACTS", "OUT_OF_SCOPE"}
        or validated_count == 0
    )

    summary = ValidationSummary(
        total_claims=len(validated_claims),
        validated_claims=validated_count,
        partially_supported_claims=partial_count,
        unsupported_claims=unsupported_count,
        invalid_reference_claims=invalid_ref_count,
        invalid_quotation_claims=invalid_quote_count,
        contradicted_claims=contradicted_count,
        requires_review_claims=review_count,
        total_quotations=total_quotes,
        valid_quotations=valid_quotes,
        invalid_quotations=invalid_quotes,
        rejected_evidence_ids=rejected_ids,
        missing_required_provisions=global_missing_provs,
        answer_withheld_policy_enabled=False,
        notes=notes,
    )

    return ValidatedLlmResult(
        status=resolved_status,
        status_reason=resolved_reason,
        answer_summary=answer_summary,
        claims=validated_claims,
        citations=list(citations_by_eid.values()),
        validation_summary=summary,
        uncertainty=UncertaintyInfo(
            insufficient_evidence=insufficient,
            missing_information=[m.strip() for m in raw_output.missing_information if m.strip()],
            rejected_evidence_ids=rejected_ids,
            conflicts=validated_conflicts if resolved_status == "CONFLICT" else [],
            notes=notes,
        ),
    )
