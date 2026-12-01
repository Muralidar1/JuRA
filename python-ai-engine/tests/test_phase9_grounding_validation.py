"""
tests/test_phase9_grounding_validation.py

Phase 9 Unit & Pipeline Validation Tests covering:
- Structured claim validation statuses & confidence separation
- Evidence ID, cross-query, release, temporal-eligibility & hydration checks
- Exact quotation & offset validation (no silent repair, no cross-chunk acceptance)
- Layer B probabilistic lexical support assessment
- Layer C conflict validation
- Status precedence (zero validated claims != ANSWERED, PARTIAL_EVIDENCE, ANSWER_WITHHELD disabled)
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.config.settings import Settings
from app.models.rag_contracts import BasicRagRequest, RetrievedChunkEvidence
from app.rag.rag_service import BasicRagService
from app.utils.exceptions import JuraServiceError
from app.validation.claim_validator import parse_and_validate_llm_output


REL_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
WRONG_REL = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
VER_ELIG = "44444444-4444-4444-8444-444444444001"
VER_INELIG = "44444444-4444-4444-8444-444444444999"


def _ev(cid: str, text: str, ver: str = VER_ELIG, rel: str = REL_ID, resolved: bool = True) -> RetrievedChunkEvidence:
    return RetrievedChunkEvidence(
        chunk_id=cid,
        point_id=f"pt-{cid}",
        score=0.9,
        instrument_id="inst-1",
        provision_id="prov-1",
        provision_version_id=ver,
        document_id="doc-1",
        corpus_release_id=rel,
        section_number="34",
        heading="District Commission Jurisdiction",
        page_start=1,
        page_end=2,
        text=text,
        text_resolved=resolved,
    )


def test_valid_claim_and_exact_quotation_with_offsets():
    text = "District Commission shall have jurisdiction up to fifty lakh rupees."
    ev = [_ev("c1", text)]
    raw = json.dumps({
        "status": "ANSWERED",
        "answer_summary": "District Commission hears claims up to fifty lakh rupees.",
        "claims": [{
            "claim_id": "c-1",
            "statement": "District Commission shall have jurisdiction up to fifty lakh rupees.",
            "evidence_ids": ["c1"],
            "confidence": 0.92,
            "quotations": [{"evidence_id": "c1", "quoted_text": "fifty lakh rupees", "start_offset": 50, "end_offset": 67}],
        }],
    })
    res = parse_and_validate_llm_output(raw, ["c1"], evidence_items=ev, expected_corpus_release_id=REL_ID, eligible_provision_version_ids=[VER_ELIG])
    assert res.claims[0].validation_status == "VALIDATED"
    assert res.claims[0].quotation_references[0].quotation_validation_status == "VALID"
    assert res.claims[0].citation_references[0].section_number == "34"
    assert res.validation_summary.validated_claims == 1
    assert res.validation_summary.valid_quotations == 1


def test_claim_with_no_evidence_and_high_confidence_is_unsupported():
    ev = [_ev("c1", "District Commission jurisdiction fifty lakh.")]
    raw = json.dumps({
        "status": "ANSWERED",
        "answer_summary": "Summary.",
        "claims": [{"statement": "Unsupported claim with high confidence.", "evidence_ids": [], "confidence": 0.99}],
    })
    res = parse_and_validate_llm_output(raw, ["c1"], evidence_items=ev)
    assert res.claims[0].validation_status == "UNSUPPORTED"
    assert res.claims[0].confidence == 0.99
    assert res.validation_summary.validated_claims == 0


def test_fabricated_cross_query_wrong_release_ineligible_and_unhydrated_evidence():
    ev = [
        _ev("c_valid", "District Commission jurisdiction fifty lakh."),
        _ev("c_wrong_rel", "Wrong release text.", rel=WRONG_REL),
        _ev("c_inelig", "Ineligible version text.", ver=VER_INELIG),
        _ev("c_unhyd", "", resolved=False),
    ]
    raw = json.dumps({
        "status": "ANSWERED",
        "answer_summary": "Summary.",
        "claims": [
            {"statement": "Fabricated ref", "evidence_ids": ["fabricated-999"]},
            {"statement": "Wrong release ref", "evidence_ids": ["c_wrong_rel"]},
            {"statement": "Ineligible ref", "evidence_ids": ["c_inelig"]},
            {"statement": "Unhydrated ref", "evidence_ids": ["c_unhyd"]},
        ],
    })
    res = parse_and_validate_llm_output(
        raw,
        ["c_valid", "c_wrong_rel", "c_inelig", "c_unhyd"],
        evidence_items=ev,
        expected_corpus_release_id=REL_ID,
        eligible_provision_version_ids=[VER_ELIG],
    )
    assert res.claims[0].validation_status == "INVALID_EVIDENCE_REFERENCE"
    assert res.claims[1].validation_status == "TEMPORALLY_INELIGIBLE"
    assert res.claims[2].validation_status == "TEMPORALLY_INELIGIBLE"
    assert res.claims[3].validation_status == "TEMPORALLY_INELIGIBLE"
    assert res.validation_summary.validated_claims == 0


def test_fabricated_altered_wrong_evidence_and_offset_mismatch_quotations():
    ev = [
        _ev("c1", "District Commission shall have jurisdiction up to fifty lakh rupees."),
        _ev("c2", "State Commission hears appeals against District Commission orders."),
    ]
    raw = json.dumps({
        "status": "ANSWERED",
        "answer_summary": "Summary.",
        "claims": [
            {
                "statement": "District Commission jurisdiction",
                "evidence_ids": ["c1"],
                "quotations": [{"evidence_id": "c1", "quoted_text": "one crore rupees"}],
            },
            {
                "statement": "District Commission jurisdiction",
                "evidence_ids": ["c1"],
                "quotations": [{"evidence_id": "c1", "quoted_text": "fifty lakh rupees."}],  # trailing period altered? Actually '.' is in c1; alter word:
            },
            {
                "statement": "District Commission jurisdiction",
                "evidence_ids": ["c1"],
                "quotations": [{"evidence_id": "c1", "quoted_text": "State Commission hears appeals"}],  # exists in c2, NOT c1!
            },
            {
                "statement": "District Commission jurisdiction",
                "evidence_ids": ["c1"],
                "quotations": [{"evidence_id": "c1", "quoted_text": "fifty lakh", "start_offset": 0, "end_offset": 10}],
            },
        ],
    })
    # Fix claim 2 to actually alter punctuation/words
    parsed = json.loads(raw)
    parsed["claims"][1]["quotations"][0]["quoted_text"] = "fifty lakhs rupees"
    res = parse_and_validate_llm_output(json.dumps(parsed), ["c1", "c2"], evidence_items=ev)
    assert res.claims[0].validation_status == "INVALID_QUOTATION"
    assert res.claims[1].validation_status == "INVALID_QUOTATION"
    assert res.claims[2].validation_status == "INVALID_QUOTATION"
    assert res.claims[3].quotation_references[0].quotation_validation_status == "OFFSET_MISMATCH"
    assert res.validation_summary.invalid_quotations == 4


def test_partial_support_unsupported_lexical_and_contradiction():
    ev = [
        _ev("c1", "District Commission shall have jurisdiction up to fifty lakh rupees."),
        _ev("c2", "District Commission shall not entertain claims exceeding fifty lakh rupees."),
    ]
    raw = json.dumps({
        "status": "ANSWERED",
        "answer_summary": "Mixed claims.",
        "claims": [
            {"statement": "District Commission has jurisdiction up to fifty lakh rupees.", "evidence_ids": ["c1", "bad-id"]},
            {"statement": "Criminal imprisonment of ten years applies to delayed refunds.", "evidence_ids": ["c1"]},
        ],
    })
    res = parse_and_validate_llm_output(raw, ["c1", "c2"], evidence_items=ev)
    assert res.claims[0].validation_status == "PARTIALLY_SUPPORTED"
    assert res.claims[1].support_classification == "NOT_SUPPORTED"
    assert res.claims[1].validation_status == "REQUIRES_REVIEW"

    # Validated conflict
    raw_conflict = json.dumps({
        "status": "CONFLICT",
        "answer_summary": "Conflicting rules.",
        "claims": [
            {"statement": "District Commission hears up to fifty lakh.", "evidence_ids": ["c1"]},
            {"statement": "District Commission hears up to one crore.", "evidence_ids": ["c2"]},
        ],
        "conflicts": [{
            "claim_a": "District Commission hears up to fifty lakh.",
            "evidence_ids_a": ["c1"],
            "claim_b": "District Commission hears up to one crore.",
            "evidence_ids_b": ["c2"],
            "conflict_type": "DIRECT_CONTRADICTION",
            "same_legal_context": True,
            "conflict_reason": "Incompatible pecuniary limits.",
        }],
    })
    res_conf = parse_and_validate_llm_output(raw_conflict, ["c1", "c2"], evidence_items=ev)
    assert res_conf.status == "CONFLICT"
    assert res_conf.claims[0].validation_status == "CONTRADICTED"


def test_rag_service_status_precedence_no_evidence_and_invalid_llm_output():
    settings = Settings(APP_ENV="test", DATABASE_URL="postgresql://u:p@localhost:5432/jura")

    class _EmptyRetriever:
        def validate_query(self, q): return q.strip()
        def validate_corpus_release_id(self, r): return r.strip()
        def retrieve(self, **_kw): return [], [], 0

    class _Llm:
        provider_name = "mock"
        model_name = "mock-1"
        def __init__(self, out): self._out = out
        def generate_structured(self, **_kw): return self._out

    svc_empty = BasicRagService(settings, _EmptyRetriever(), llm_provider=_Llm("{}"))
    r_empty = svc_empty.answer_question(BasicRagRequest(query="Section 34?", corpus_release_id=REL_ID))
    assert r_empty.status == "INSUFFICIENT_EVIDENCE"

    class _OneRetriever:
        def validate_query(self, q): return q.strip()
        def validate_corpus_release_id(self, r): return r.strip()
        def retrieve(self, **_kw): return [_ev("c1", "District Commission shall have jurisdiction up to fifty lakh rupees.")], [], 1

    # Zero validated claims -> INSUFFICIENT_EVIDENCE even if LLM claims ANSWERED
    svc_bad_claim = BasicRagService(settings, _OneRetriever(), llm_provider=_Llm(json.dumps({
        "status": "ANSWERED",
        "answer_summary": "Summary",
        "claims": [{"statement": "Claim with fake ID", "evidence_ids": ["fake-1"]}],
    })))
    r_bad = svc_bad_claim.answer_question(BasicRagRequest(query="Section 34?", corpus_release_id=REL_ID, eligible_provision_version_ids=[VER_ELIG]))
    assert r_bad.status == "INSUFFICIENT_EVIDENCE"

    # Mixed 1 validated + 1 unsupported -> PARTIAL_EVIDENCE
    svc_partial = BasicRagService(settings, _OneRetriever(), llm_provider=_Llm(json.dumps({
        "status": "ANSWERED",
        "answer_summary": "Summary",
        "claims": [
            {"statement": "District Commission shall have jurisdiction up to fifty lakh rupees.", "evidence_ids": ["c1"]},
            {"statement": "Unsupported claim.", "evidence_ids": []},
        ],
    })))
    r_part = svc_partial.answer_question(BasicRagRequest(query="Section 34?", corpus_release_id=REL_ID, eligible_provision_version_ids=[VER_ELIG]))
    assert r_part.status == "PARTIAL_EVIDENCE"

    # Invalid JSON -> FAILED
    svc_invalid = BasicRagService(settings, _OneRetriever(), llm_provider=_Llm("not json"))
    r_inv = svc_invalid.answer_question(BasicRagRequest(query="Section 34?", corpus_release_id=REL_ID, eligible_provision_version_ids=[VER_ELIG]))
    assert r_inv.status == "FAILED"
    assert r_inv.error_code == "INVALID_LLM_OUTPUT"


def test_lexical_overlap_cannot_falsely_validate_negation_amounts_dates_or_interpretations():
    ev = [
        _ev("c1", "District Commission shall have jurisdiction up to fifty lakh rupees. Act commenced on 20 July 2020."),
        _ev("c2", "State Commission hears appeals against District Commission orders."),
    ]
    cases = [
        # 1. Positive supporting statement -> VALIDATED
        ("District Commission shall have jurisdiction up to fifty lakh rupees.", "c1", [], "VALIDATED"),
        # 2. Negated version -> REQUIRES_REVIEW (never VALIDATED)
        ("District Commission shall not have jurisdiction up to fifty lakh rupees.", "c1", [], "REQUIRES_REVIEW"),
        # 3. Contradictory amount -> REQUIRES_REVIEW
        ("District Commission shall have jurisdiction up to eighty lakh rupees.", "c1", [], "REQUIRES_REVIEW"),
        # 4. Contradictory date -> REQUIRES_REVIEW
        ("Act commenced on 20 July 2025.", "c1", [], "REQUIRES_REVIEW"),
        # 5. Same subject, unsupported assertion -> REQUIRES_REVIEW
        ("District Commission awards criminal imprisonment for delayed refunds.", "c1", [], "REQUIRES_REVIEW"),
        # 6. Exact quotation with unsupported interpretation -> REQUIRES_REVIEW
        ("Therefore all corporate mergers are void under fifty lakh rupees.", "c1", [{"evidence_id": "c1", "quoted_text": "fifty lakh rupees"}], "REQUIRES_REVIEW"),
        # 7. Lexically similar but logically opposite -> REQUIRES_REVIEW
        ("State Commission lacks appellate jurisdiction over District Commission orders.", "c2", [], "REQUIRES_REVIEW"),
    ]
    for stmt, eid, quotes, expected_status in cases:
        raw = json.dumps({
            "status": "ANSWERED",
            "answer_summary": "Summary.",
            "claims": [{"statement": stmt, "evidence_ids": [eid], "quotations": quotes, "confidence": 0.99}],
        })
        res = parse_and_validate_llm_output(raw, ["c1", "c2"], evidence_items=ev, expected_corpus_release_id=REL_ID, eligible_provision_version_ids=[VER_ELIG])
        assert res.claims[0].validation_status == expected_status, f"Failed for: {stmt}"


def test_genuine_contradiction_vs_non_conflicting_and_invalid_conflict_refs():
    ev = [
        _ev("c1", "District Commission pecuniary limit is fifty lakh rupees."),
        _ev("c2", "District Commission pecuniary limit is one crore rupees."),
        _ev("c3", "State Commission hears appeals against District Commission orders."),
    ]
    # 1. Genuine conflict in same legal context with two valid retrieved eligible chunks -> CONFLICT
    raw_genuine = json.dumps({
        "status": "CONFLICT",
        "answer_summary": "Conflicting pecuniary limits.",
        "claims": [
            {"statement": "District Commission pecuniary limit is fifty lakh rupees.", "evidence_ids": ["c1"]},
            {"statement": "District Commission pecuniary limit is one crore rupees.", "evidence_ids": ["c2"]},
        ],
        "conflicts": [{
            "claim_a": "District Commission pecuniary limit is fifty lakh rupees.",
            "evidence_ids_a": ["c1"],
            "claim_b": "District Commission pecuniary limit is one crore rupees.",
            "evidence_ids_b": ["c2"],
            "conflict_type": "DIRECT_CONTRADICTION",
            "same_legal_context": True,
            "conflict_reason": "Two eligible provisions specify incompatible pecuniary limits.",
        }],
    })
    res_genuine = parse_and_validate_llm_output(raw_genuine, ["c1", "c2", "c3"], evidence_items=ev)
    assert res_genuine.status == "CONFLICT"
    assert len(res_genuine.uncertainty.conflicts) == 1
    assert res_genuine.uncertainty.conflicts[0].evidence_ids_a == ["c1"]
    assert res_genuine.uncertainty.conflicts[0].evidence_ids_b == ["c2"]

    # 2. Different subjects (same_legal_context=False) -> NOT CONFLICT
    raw_diff_subj = json.loads(raw_genuine)
    raw_diff_subj["conflicts"][0]["same_legal_context"] = False
    res_diff = parse_and_validate_llm_output(json.dumps(raw_diff_subj), ["c1", "c2", "c3"], evidence_items=ev)
    assert res_diff.status != "CONFLICT"
    assert res_diff.uncertainty.conflicts == []

    # 3. Invalid evidence ref in conflict -> NOT CONFLICT
    raw_bad_ref = json.loads(raw_genuine)
    raw_bad_ref["conflicts"][0]["evidence_ids_b"] = ["nonexistent-chunk"]
    res_bad = parse_and_validate_llm_output(json.dumps(raw_bad_ref), ["c1", "c2", "c3"], evidence_items=ev)
    assert res_bad.status != "CONFLICT"
    assert res_bad.uncertainty.conflicts == []
