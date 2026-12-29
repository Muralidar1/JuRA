# Phase 6 — Answer Withholding (`ANSWER_WITHHELD`) Policy Decisions

**Status:** **BLOCKED — NO APPROVED POLICY IN REPOSITORY**  
**Owner:** Legal / Product / Safety Owner

---

## 1. Repository Inspection Result
- A full search of repository documentation, migrations, Java services, and Python modules confirmed **no approved answer-withholding policy** exists.
- The earlier unsafe heuristic (`100% hallucinated citations → ANSWER_WITHHELD`) was removed.
- Currently:
  - Hallucinated citations are stripped by `claim_validator.py`, recorded in `rejected_evidence_ids`, and produce `INSUFFICIENT_EVIDENCE` when no verified claims remain.
  - `ANSWER_WITHHELD` is excluded from `AllowedLlmStatus` in `claim_validator.py` and from `SYSTEM_PROMPT` in `prompt_builder.py`; any LLM attempt to emit `ANSWER_WITHHELD` is rejected as `INVALID_LLM_OUTPUT`.
  - Java retains `QueryStatus.ANSWER_WITHHELD` in the enum and `QueryPersistenceService.mapPythonStatus` purely for future contract readiness.

---

## 2. Decisions Required Before Enabling `ANSWER_WITHHELD`

1. **Recognized Withholding Reasons:** Define an explicit server-side enum of valid withholding reason codes (e.g., `LEGAL_ADVICE_REQUESTED`, `UNAUTHORIZED_JURISDICTION`, `SAFETY_POLICY_VIOLATION`, `UNRESOLVED_TEMPORAL_AMBIGUITY`).
2. **Trigger Authority:** Specify which conditions are evaluated deterministically by Java/Python backend rules vs. structured LLM classification.
3. **User-Facing Messaging & Persistence:** Confirm standard user-facing `answer_summary` / disclaimer text and whether `final_response` should retain retrieved `evidence` metadata when an answer is withheld.
4. **Distinction from Existing Statuses:** Confirm exact boundaries between `OUT_OF_SCOPE`, `INSUFFICIENT_EVIDENCE`, `NEEDS_FACTS`, and `ANSWER_WITHHELD`.
