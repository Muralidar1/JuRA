# JuRA — Phase 6 Final Acceptance Report

**Final Acceptance Decision:** **`ACCEPTED WITH DOCUMENTED DOMAIN LIMITATIONS`**

---

## 1. Original Phase 6 Requirements
- Clear responsibility separation (Java owns auth, identity, history, orchestration, release selection, temporal decisions; Python owns retrieval, ranking, evidence preparation, generation, validation; React talks only to Java).
- Documented Java–Python internal API contract (`docs/phase6-internal-api-contract.md`).
- Dedicated Spring HTTP client (`PythonRagClient`) with connection/response timeouts, error mapping, correlation IDs, structured logging, and safe retry policy.
- Persistent query lifecycle (`PENDING → PROCESSING → terminal`) using short database transactions (`Python` called outside any DB transaction).
- Integration tests and live end-to-end verification.

## 2. Architecture Ownership Verification
- **Authentication & User Identity:** Java (`JwtAuthenticationFilter`, `CustomUserDetailsService`, `users.email` PK, `@AuthenticationPrincipal`).
- **Query History & Orchestration:** Java (`legal_queries` in `V6__legal_queries_schema.sql`, `QueryController`, `QueryOrchestrationService`, `QueryPersistenceService`).
- **Corpus Release Selection:** Java (`PUBLISHED` releases only via `CorpusReleaseRepository`).
- **Legal Temporal Applicability:** Java-owned boundary (`eligible_provision_version_ids`), with date-based `asOfDate` rules documented as **PENDING DOMAIN APPROVAL**.
- **Retrieval, Ranking, Generation, Validation:** Python (`SemanticRetriever`, `prompt_builder.py`, `llm_provider.py`, `claim_validator.py`).
- **Authoritative Text:** PostgreSQL (`legal_chunks`), hydrated via Java `POST /api/internal/chunks/hydrate`; Qdrant stores vectors and searchable metadata only.

## 3. Java–Python Contract Verification
- Documented in `docs/phase6-internal-api-contract.md`.
- Java sends `query_id`, `query`, `corpus_release_id`, `eligible_provision_version_ids`, `top_k`, `min_score`, `filters`, and header `X-Correlation-ID`.
- Python echoes `query_id` and `X-Correlation-ID`, enforces `corpus_release_id` and `eligible_provision_version_ids`, and returns `BasicRagResponse`.

## 4. Query Lifecycle Verification
- Implemented in `QueryPersistenceService` with strict transition guards: `PENDING → PROCESSING → {ANSWERED, PARTIAL, NEEDS_FACTS, CONFLICT, INSUFFICIENT_EVIDENCE, OUT_OF_SCOPE, ANSWER_WITHHELD, FAILED}`.
- Terminal states cannot be overwritten; invalid transitions throw `IllegalStateException`.

## 5. Database Persistence Verification
- `V6__legal_queries_schema.sql` persists `id`, `user_email` (FK to `users.email`), `corpus_release_id` (FK to `corpus_releases.id`), `correlation_id`, `original_query`, `status`, `final_response` (JSONB), `error_code`, `error_message`, `created_at`, `processing_started_at`, `completed_at`, `updated_at`.
- `QueryOrchestrationService.submitQuery` executes `createPendingQuery` (TX 1), `markProcessing` (TX 2), `pythonRagClient.query` (**no TX**), and `completeQuery`/`failQuery` (TX 3).

## 6. Idempotency Verification
- `QueryIdempotencyStore` (`python-ai-engine/app/rag/idempotency.py`) uses SQLite WAL with `BEGIN IMMEDIATE` transactions, SHA-256 request fingerprinting (`409 IDEMPOTENCY_CONFLICT` on mismatch), `IN_PROGRESS` lease recovery (`lease_seconds`), TTL + `max_entries` eviction, and `503 DependencyUnavailableError` on store failure.
- Verified across threads, 2 separate OS processes (`multiprocessing`), 2 live `uvicorn --workers 2` processes, and worker restart.

## 7. Conflict Validation Verification
- `ConflictPair` in `rag_contracts.py` and `_validate_conflicts` in `claim_validator.py` require two distinct verified evidence-backed claims in the same legal context (`same_legal_context == True`) with an explicit `conflict_type` and `conflict_reason`.
- Agreeing chunks, different-context/version claims (`same_legal_context=False`), and hallucinated evidence references are rejected/downgraded.

## 8. Evidence Validation Verification
- Python enforces `corpus_release_id` and `eligible_provision_version_ids` in Qdrant and post-hydration (`[]` abstains immediately).
- Java `QueryPersistenceService.validatePythonDecisionBoundaries` rejects `null` `eligibleVersionIds`, rejects non-empty `evidence` when `eligibleVersionIds` is empty, and validates every evidence item's `corpusReleaseId` and `provisionVersionId`.

## 9. Temporal Applicability Status
- **BLOCKED (Pending Domain Approval):** Documented in `docs/PHASE_6_TEMPORAL_POLICY_DECISIONS.md`. Half-open `[valid_from, valid_to)` is preserved; `NULL` date semantics, `LegalStatus` eligibility, and missing `asOfDate` defaults await domain sign-off.

## 10. `ANSWER_WITHHELD` Policy Status
- **BLOCKED (No Approved Policy):** Documented in `docs/PHASE_6_WITHHOLDING_POLICY_DECISIONS.md`. Excluded from LLM generation; LLM attempts to emit `ANSWER_WITHHELD` are rejected as `INVALID_LLM_OUTPUT`.

## 11. Deployment Restrictions
- SQLite WAL idempotency safely supports **single-host** multi-worker deployments (`uvicorn --workers N`). Multi-host horizontal scaling requires migrating the idempotency store to a shared network store (e.g., PostgreSQL or Redis).

## 12. Retry Policy
- `app.ai.max-retries` remains `0` in `application.yml` and `PythonRagClient` (single attempt per `POST /rag/query` call).

## 13. Java Test Results
- `mvn test`: **67 passed, 0 failures, 0 errors, 0 skipped** (`BUILD SUCCESS`).

## 14. Python Test Results
- `python -m pytest tests -v`: **44 passed, 1 deselected** (`-m 'not integration'` in `pyproject.toml`, excluding the live-Qdrant marker).

## 15. Live End-to-End Verification Results
- Verified against isolated Docker PostgreSQL (`5435`), Docker Qdrant (`6337`), Spring Boot (`8083`), 2-worker FastAPI (`uvicorn --workers 2` on `8003`), and local mock LLM (`18089`):
  - `S1_ANSWERED`, `S2_PARTIAL`, `S3_EMPTY_EVIDENCE`, `S3B_EMPTY_ELIGIBLE_LIST`, `S3C_EXTENDED_NEEDS_FACTS`, `S3D_MULTIWORKER_AND_RESTART_IDEMPOTENCY` (`llm_calls=1`, `conflict_http=409`), `S3E_CONFLICT_AND_S3F_WITHHELD_BLOCKED` (`CONFLICT` persisted, `ANSWER_WITHHELD` rejected `502`), `S4_UNAVAILABLE` (`503`), `S5_TIMEOUT` (`504`), `S6_MALFORMED` (`502`), `S7_FAILED_LLM` (`502`), `S8_OWNERSHIP_AND_S10_HISTORY` (`403` / 8 rows), `S9_INELIGIBLE_REJECTED` (`502`), `S9B_WRONG_RELEASE_REJECTED` (`502`), `S9C_EMPTY_ELIGIBLE_WITH_EVIDENCE_REJECTED` (`502`), `S11_NO_DUPLICATE_RETRY` (`calls=1`, `503`).

## 16. Remaining Blockers
1. Legal temporal applicability domain decisions (`docs/PHASE_6_TEMPORAL_POLICY_DECISIONS.md`; MVP operating policy in `docs/PHASE_7_TEMPORAL_OPERATING_POLICY.md`).
2. `ANSWER_WITHHELD` policy definition (`docs/PHASE_6_WITHHOLDING_POLICY_DECISIONS.md`; MVP status in `docs/PHASE_7_WITHHOLDING_POLICY_STATUS.md`).
3. Single-host deployment constraint and `max-retries: 0` (`docs/PHASE_7_DEPLOYMENT_DECISIONS.md`).

## 17. Files Changed (Phase 6)
- **Java Main:** `PythonRagClient.java`, `RagQueryRequest.java`, `RagResponseDto.java`, `application.yml`, `QueryController.java`, `SubmitQueryRequest.java`, `LegalQueryResponse.java`, `LegalQuery.java`, `QueryStatus.java`, `LegalQueryRepository.java`, `QueryOrchestrationService.java`, `QueryPersistenceService.java`, `V6__legal_queries_schema.sql`.
- **Java Tests:** `PythonRagClientTest.java`, `QueryControllerIntegrationTest.java`, `QueryPersistenceServiceTest.java`.
- **Python Main:** `api/rag.py`, `config/settings.py`, `main.py`, `models/rag_contracts.py`, `rag/idempotency.py`, `rag/prompt_builder.py`, `rag/rag_service.py`, `retrieval/retriever.py`, `validation/claim_validator.py`, `vectorstore/qdrant_service.py`.
- **Python Tests:** `tests/test_rag_pipeline.py`.
- **Documentation:** `docs/phase6-internal-api-contract.md`, `docs/PHASE_6_TEMPORAL_POLICY_DECISIONS.md`, `docs/PHASE_6_WITHHOLDING_POLICY_DECISIONS.md`, `docs/PHASE_6_FINAL_ACCEPTANCE_REPORT.md`.

## 18. Final Acceptance Decision
**`ACCEPTED WITH DOCUMENTED DOMAIN LIMITATIONS`**
