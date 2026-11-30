# JuRA — Phase 7 Answer Withholding (`ANSWER_WITHHELD`) Policy Status

**Status:** **DISABLED PENDING APPROVED POLICY**

---

## 1. MVP Policy
- `ANSWER_WITHHELD` remains **unavailable** for LLM-generated responses in the MVP.
- Any LLM response attempting to emit `status: "ANSWER_WITHHELD"` is rejected server-side by `claim_validator.py` (`AllowedLlmStatus` excludes `ANSWER_WITHHELD`, raising `INVALID_LLM_OUTPUT` / HTTP `502` via Java).
- Hallucinated citations are **never** classified as `ANSWER_WITHHELD`; citation validation failures are stripped into `rejected_evidence_ids` / `unverified_evidence_ids` and result in `INSUFFICIENT_EVIDENCE` or `PARTIAL_EVIDENCE`.
- No withholding reason codes are invented.
- Existing statuses (`NEEDS_FACTS`, `INSUFFICIENT_EVIDENCE`, `OUT_OF_SCOPE`, `PARTIAL_EVIDENCE`, `CONFLICT`, `ANSWERED`, `FAILED`) are used strictly according to their validated definitions.
- Java retains `QueryStatus.ANSWER_WITHHELD` in `QueryPersistenceService.mapPythonStatus` purely for future contract compatibility once an approved policy is defined (`docs/PHASE_6_WITHHOLDING_POLICY_DECISIONS.md`).
