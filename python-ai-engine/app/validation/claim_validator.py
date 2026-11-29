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
from typing import Literal, Optional, Sequence

from pydantic import BaseModel, Field, ValidationError

from app.models.rag_contracts import ConflictPair, RagClaim, UncertaintyInfo
from app.utils.exceptions import JuraServiceError

AllowedLlmStatus = Literal[
    "ANSWERED",
    "PARTIAL_EVIDENCE",
    "INSUFFICIENT_EVIDENCE",
    "NEEDS_FACTS",
    "CONFLICT",
    "OUT_OF_SCOPE",
]


class RawLlmClaim(BaseModel):
    statement: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class RawLlmRagOutput(BaseModel):
    status: Optional[AllowedLlmStatus] = None
    status_reason: Optional[str] = None
    answer_summary: str = Field(..., min_length=1)
    claims: list[RawLlmClaim] = Field(default_factory=list)
    conflicts: list[ConflictPair] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False


class ValidatedLlmResult(BaseModel):
    status: Optional[AllowedLlmStatus] = None
    status_reason: Optional[str] = None
    answer_summary: str
    claims: list[RagClaim]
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


def parse_and_validate_llm_output(
    raw_text: str,
    allowed_evidence_ids: Sequence[str],
) -> ValidatedLlmResult:
    """
    Parse LLM JSON output, validate extended status values and conflict pairs,
    and validate every suggested evidence_id against `allowed_evidence_ids`.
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

    allowed_set = set(allowed_evidence_ids)
    validated_claims: list[RagClaim] = []
    rejected_ids: list[str] = []
    notes: list[str] = []

    for raw_claim in raw_output.claims:
        verified: list[str] = []
        unverified: list[str] = []
        for eid in raw_claim.evidence_ids:
            if eid in allowed_set:
                if eid not in verified:
                    verified.append(eid)
            else:
                if eid not in unverified:
                    unverified.append(eid)
                if eid not in rejected_ids:
                    rejected_ids.append(eid)
        validated_claims.append(
            RagClaim(
                statement=raw_claim.statement.strip(),
                evidence_ids=verified,
                unverified_evidence_ids=unverified,
            )
        )

    if rejected_ids:
        notes.append(
            f"Backend stripped {len(rejected_ids)} unverified/hallucinated evidence ID(s) suggested by the LLM."
        )

    has_unsupported_claim = any(len(c.evidence_ids) == 0 for c in validated_claims)
    if has_unsupported_claim:
        notes.append("One or more claims lack verified supporting evidence IDs.")

    validated_conflicts = _validate_conflicts(raw_output.conflicts, allowed_set, rejected_ids)
    resolved_status: Optional[AllowedLlmStatus] = raw_output.status
    resolved_reason = raw_output.status_reason.strip() if raw_output.status_reason else None
    answer_summary = raw_output.answer_summary.strip()

    # Server-side structured CONFLICT validation
    if resolved_status == "CONFLICT" and not validated_conflicts:
        resolved_status = (
            "PARTIAL_EVIDENCE" if any(c.evidence_ids for c in validated_claims) else "INSUFFICIENT_EVIDENCE"
        )
        resolved_reason = (
            "CONFLICT status rejected: no validated incompatible claim pair in the same legal context."
        )
        notes.append(resolved_reason)

    if resolved_reason and resolved_reason not in notes:
        notes.append(resolved_reason)

    insufficient = (
        raw_output.insufficient_evidence
        or resolved_status in {"INSUFFICIENT_EVIDENCE", "NEEDS_FACTS", "OUT_OF_SCOPE"}
        or (len(validated_claims) > 0 and all(len(c.evidence_ids) == 0 for c in validated_claims))
    )

    return ValidatedLlmResult(
        status=resolved_status,
        status_reason=resolved_reason,
        answer_summary=answer_summary,
        claims=validated_claims,
        uncertainty=UncertaintyInfo(
            insufficient_evidence=insufficient,
            missing_information=[m.strip() for m in raw_output.missing_information if m.strip()],
            rejected_evidence_ids=rejected_ids,
            conflicts=validated_conflicts if resolved_status == "CONFLICT" else [],
            notes=notes,
        ),
    )
