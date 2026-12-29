# JuRA — Frontend API Integration Guide (Phase 11A Handoff)

> **Scope:** Documents only implemented Spring Boot REST endpoints and DTOs (`backend/src/main/java/com/jura/jura_backend`). React UI implementation is deferred to Phase 11B.

## 1. Base URL, CORS & Authentication Expectations
- **Base URL (Local Dev / Docker):** `http://localhost:8080`
- **CORS:** Explicitly configured via `CORS_ALLOWED_ORIGINS` (default `http://localhost:5173,http://localhost:3000`) with `allowCredentials=true` and exposed headers `Authorization`, `X-Correlation-ID`.
- **JWT Handling:**
  - Stateless `Bearer` JWT returned on `/api/auth/register` and `/api/auth/login`.
  - Send `Authorization: Bearer <token>` on all protected endpoints.
  - Optional `X-Correlation-ID` header is echoed back in responses.
  - Note: No refresh-token or server-side logout endpoint is implemented; client clears the token on logout/401.

---

## 2. Authentication & User API

### `POST /api/auth/register` (Public, Rate-Limited)
- **Request (`RegisterRequest`):**
  ```json
  {
    "email": "user@example.com",
    "password": "secret123",
    "name": "Alice",
    "phoneNumber": "+919876543210"
  }
  ```
  (`phoneNumber` is optional; accepts JSON aliases `phone`, `phNo`, `ph_no`; `password` min length 6).
- **Response (`201 Created` — `AuthResponse`):**
  ```json
  {
    "token": "<jwt>",
    "tokenType": "Bearer",
    "expiresIn": 86400,
    "user": {
      "email": "user@example.com",
      "name": "Alice",
      "role": "USER",
      "phoneNumber": "+919876543210",
      "createdAt": "2026-12-01T00:00:00Z"
    }
  }
  ```

### `POST /api/auth/login` (Public, Rate-Limited)
- **Request (`LoginRequest`):** `{ "email": "...", "password": "..." }`
- **Response (`200 OK` — `AuthResponse`):** Same structure as `/register`.

### `GET /api/users/me` (Authenticated)
- **Response (`200 OK` — `UserResponse`):** `email`, `name`, `role`, `phoneNumber`, `createdAt`.

---

## 3. Legal Research Query API (`/api/queries`, Authenticated)

### `POST /api/queries` (Rate-Limited)
- **Request (`SubmitQueryRequest`):**
  - `query` (string, required, non-blank, max 2000 chars)
  - `corpusReleaseId` (UUID, optional — defaults to active release if omitted)
  - `topK` (integer, optional, default `5`, range `1..50`)
  - `minScore` (double, optional, range `-1.0..1.0`)
  - `documentType` (string, optional)
  - `legalStatus` (string, optional)
  - `dateFacts` (`Map<DateRole, LocalDate>`, optional — keys e.g. `TRANSACTION_DATE`, `FILING_DATE`, `EVENT_DATE`, `OFFENSE_DATE`, `CONTRACT_DATE`, `ASSESSMENT_DATE`, `NOTICE_DATE`, `ENFORCEMENT_REFERENCE_DATE`; ISO `YYYY-MM-DD`)
  - `preferredDateRole` (`DateRole`, optional)
  - `proceedingType` (string, optional)
  - `jurisdiction` (string, optional)
  - `applyTemporalFiltering` (boolean, optional — if supplied, `@AssertTrue` rejects `false`)

- **Response (`200 OK` — `LegalQueryResponse`):**
  - **Lifecycle & Identity:** `queryId` (UUID), `userEmail`, `corpusReleaseId` (UUID), `correlationId`, `originalQuery`
  - **Statuses (`QueryStatus`):** `PENDING`, `PROCESSING`, `ANSWERED`, `PARTIAL_EVIDENCE`, `INSUFFICIENT_EVIDENCE`, `NEEDS_FACTS`, `CONFLICT`, `OUT_OF_SCOPE`, `TEMPORAL_UNCERTAIN`, `TEMPORAL_NON_APPLICABLE`, `FAILED` (`status`, `answerStatus`)
  - **Grounded Answer:** `directAnswer`, `disclaimer`
  - **Claims (`claims`: `RagClaimDto[]`):**
    - `claim_id`, `statement`, `evidence_ids`, `unverified_evidence_ids`, `confidence`
    - `validation_status` (`VALIDATED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `INVALID_REFERENCE`, `INVALID_QUOTATION`, `CONTRADICTED`, `REQUIRES_REVIEW`)
    - `validation_reasons`, `support_classification`, `missing_required_provisions`
    - `citation_references` (`CitationDto[]`): `evidence_id`, `instrument_name`, `instrument_type`, `section_number`, `provision_title`, `provision_version_id`, `provision_version_number`, `document_id`, `source_document_title`, `page_start`, `page_end`, `official_source_url`, `corpus_release_id`
    - `quotation_references` (`QuotationReferenceDto[]`): `evidence_id`, `quoted_text`, `start_offset`, `end_offset`, `quotation_validation_status`, `validation_reason`
  - **Top-Level Citations & Validation:** `citations` (`CitationDto[]`), `validationSummary` (`ValidationSummaryDto`: `total_claims`, `validated_claims`, `partially_supported_claims`, `unsupported_claims`, `invalid_reference_claims`, `invalid_quotation_claims`, `contradicted_claims`, `requires_review_claims`, `total_quotations`, `valid_quotations`, `invalid_quotations`, `rejected_evidence_ids`, `missing_required_provisions`), `validatedAt`
  - **Missing Facts & Uncertainty:** `missingInformation` (`string[]`), `conflicts` (`Map[]`), `uncertainties` (`RagUncertaintyDto`)
  - **Evidence & Audit:** `response` (`RagResponseDto`, includes `evidence`: `RagEvidenceDto[]` with `chunk_id`, `score`, `instrument_id`, `provision_id`, `provision_version_id`, `document_id`, `corpus_release_id`, `section_number`, `heading`, `page_start`, `page_end`, `legal_status`, `text`, `text_resolved`, `semantic_rank`, `full_text_rank`, `rrf_score`, `exact_identifier_match`, `matched_identifier`, `expansion_depth`, `relation_type`, `retrieval_origins`, `retrieval_reason`), `temporalAuditTrace` (`TemporalAuditTrace`), `retrievalTrace` (`Map`), `retrievalTraceReference` (UUID)
  - **Timestamps & Errors:** `errorCode`, `errorMessage`, `createdAt`, `processingStartedAt`, `completedAt`, `updatedAt`

---

## 4. Query History API (`/api/queries`, Authenticated)
- **`GET /api/queries`:** Returns `LegalQueryResponse[]` for the authenticated user (no pagination parameters implemented; returns user-owned list).
- **`GET /api/queries/{queryId}`:** Returns `LegalQueryResponse` if owned by the authenticated user; returns `403 Forbidden` or `404 Not Found` otherwise.

---

## 5. Supporting Endpoints (Authenticated unless noted)
- **Health (Public):**
  - `GET /api/health` -> liveness (`status`, `service`, `timestamp`)
  - `GET /api/ready` -> readiness (`status`, `ready`, `components`: `database`, `pythonAiEngine`, `pythonDependenciesReady`; returns `503` when not ready)
- **Legal Reference Items (`/api/legal-items`):**
  - `GET /api/legal-items?type=&year=&source=&query=&page=0&size=10&sortBy=createdAt&direction=desc` -> `PageResponse<LegalItemResponse>`
  - `GET /api/legal-items/{id}` -> `LegalItemResponse`
- **Bookmarks (`/api/bookmarks`):**
  - `GET /api/bookmarks`, `POST /api/bookmarks`, `PATCH /api/bookmarks/{legalItemId}`, `DELETE /api/bookmarks/{legalItemId}`
- **Legacy Chat Sessions (`/api/chat`):**
  - `POST /api/chat/sessions`, `GET /api/chat/sessions`, `GET /api/chat/sessions/{sessionId}/messages`, `POST /api/chat/sessions/{sessionId}/messages`

---

## 6. Standard Error Response (`ApiErrorResponse`)
All client/server errors (`400`, `401`, `403`, `404`, `409`, `429`, `500`, `502`, `503`) return:
```json
{
  "timestamp": "2026-12-01T00:00:00Z",
  "status": 400,
  "error": "Bad Request",
  "message": "Validation failed for one or more fields",
  "path": "/api/queries",
  "validationErrors": [
    { "field": "query", "rejectedValue": "", "message": "Query must not be empty" }
  ]
}
```
