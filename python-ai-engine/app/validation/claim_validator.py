"""
app/validation/claim_validator.py

Parses raw LLM JSON output and validates every suggested evidence_id against
the actual set of retrieved chunk_ids supplied in the prompt context.
Hallucinated or unverified evidence IDs are stripped from `evidence_ids` and
recorded explicitly in `unverified_evidence_ids` / `rejected_evidence_ids`.
"""

from __future__ import annotations

import json
from typing import Sequence

from pydantic import BaseModel, Field, ValidationError

from app.models.rag_contracts import RagClaim, UncertaintyInfo
from app.utils.exceptions import JuraServiceError


class RawLlmClaim(BaseModel):
    statement: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class RawLlmRagOutput(BaseModel):
    answer_summary: str = Field(..., min_length=1)
    claims: list[RawLlmClaim] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = False


class ValidatedLlmResult(BaseModel):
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


def parse_and_validate_llm_output(
    raw_text: str,
    allowed_evidence_ids: Sequence[str],
) -> ValidatedLlmResult:
    """
    Parse LLM JSON output and validate every suggested evidence_id against
    `allowed_evidence_ids`. Raises JuraServiceError(INVALID_LLM_OUTPUT) on
    malformed JSON or invalid schema.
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
    insufficient = raw_output.insufficient_evidence or (
        len(validated_claims) > 0 and all(len(c.evidence_ids) == 0 for c in validated_claims)
    )
    if has_unsupported_claim:
        notes.append("One or more claims lack verified supporting evidence IDs.")

    return ValidatedLlmResult(
        answer_summary=raw_output.answer_summary.strip(),
        claims=validated_claims,
        uncertainty=UncertaintyInfo(
            insufficient_evidence=insufficient,
            missing_information=[m.strip() for m in raw_output.missing_information if m.strip()],
            rejected_evidence_ids=rejected_ids,
            notes=notes,
        ),
    )
