# JuRA — Complete Product Discovery, Feature Audit & Frontend UI/UX Requirements

> **Scope & Authority:** Evidence-based audit of the JuRA repository (`backend/`, `python-ai-engine/`, `docker-compose.yml`, `.github/workflows/ci.yml`). All findings are derived from actual source files. No React frontend exists yet (`docker-compose.yml` defines only a `frontend` placeholder under `--profile frontend`).

---

## 1. Product Overview & High-Level Architecture

**JuRA (Juristic Retrieval-Augmented Intelligence)** is an evidence-grounded, temporal-aware legal research system tailored to Indian consumer protection law (seeded corpus in `V4__seed_consumer_protection_corpus.sql`: Consumer Protection Act 1986, Consumer Protection Act 2019, Consumer Protection Jurisdiction Rules 2021, and *Neena Aneja v. Jai Prakash Associates Ltd.* (2021)). It is **not** a lawyer and **does not** provide legal advice; every grounded response carries a disclaimer and enforces strict temporal eligibility, evidence-membership, and verbatim quotation checks.

### Architecture Diagram
```text
┌─────────────────────────┐       HTTPS / REST + Bearer JWT        ┌────────────────────────────────────────┐
│  React Frontend (TBD)   │ ─────────────────────────────────────> │       Spring Boot Backend (8080)       │
│  (Phase 11B — Not Yet   │ <───────────────────────────────────── │  Auth, RateLimit, CORS, CorrelationID  │
│   Implemented)          │   JSON DTOs + X-Correlation-ID         │  Temporal Engine, Grounding Validator  │
└─────────────────────────┘                                        └──────────┬──────────────────┬──────────┘
                                                                              │                  │
                                  Internal HTTP + X-Internal-Token            │ JPA / Flyway     │
                                  + X-Correlation-ID (POST /rag/query)        │ (V1–V11)         │
                                  ┌───────────────────────────────────────────┘                  ▼
                                  ▼                                                   ┌──────────────────────┐
┌───────────────────────────────────────────┐    Internal HTTP + X-Internal-Token     │  PostgreSQL (5432)   │
│      Python FastAPI AI Engine (8000)      │ ──────────────────────────────────────> │  Users, Legal Corpus │
│  Hybrid RRF (Semantic + FTS + Exact ID +  │  /api/internal/chunks/{hydrate,search,  │  Temporal Rules,     │
│  1-Hop Relations) + Claim/Quote Validator │  register,relations/expand}            │  Queries, Traces     │
└──────────┬─────────────────────┬──────────┘                                         └──────────────────────┘
           │                     │
           │ Vector Search       │ Structured JSON Generation (optional; LLM_PROVIDER=none by default)
           ▼                     ▼
┌───────────────────┐   ┌───────────────────┐
│   Qdrant (6333)   │   │   External LLM    │
│  Chunk Vectors    │   │ (Gemini / OpenAI  │
│  (384-d MiniLM)   │   │ / Anthropic /     │
└───────────────────┘   │  Ollama / none)   │
                        └───────────────────┘
```

### Module Responsibilities
- **Spring Boot Backend (`backend/`, Java 21, Spring Boot 3.4.3):** Owns user authentication (`JwtService`, `AuthService`), rate limiting (`RateLimitFilter`), CORS (`SecurityConfig`), authoritative legal corpus (`V1`–`V11` Flyway migrations), deterministic temporal applicability (`TemporalRuleEngine`, `TemporalApplicabilityService`), query orchestration (`QueryOrchestrationService`, `QueryPersistenceService`), and authoritative grounding/quotation validation (`GroundingValidationService`).
- **Python FastAPI AI Engine (`python-ai-engine/`, Python 3.12, CPU-only PyTorch 2.15.0+cpu):** Internal RAG engine (`app/api/rag.py`, `BasicRagService`) executing Qdrant semantic retrieval (`SemanticRetriever`), hybrid RRF fusion + exact legal identifier matching + 1-hop relation expansion (`HybridRetriever`), prompt-injection boundary wrapping (`prompt_builder.py`), and claim/quote validation (`claim_validator.py`). Never exposed directly to frontend clients.
- **PostgreSQL 16 + Qdrant:** Persistent storage for users, queries, legal corpus/chunks/relations/rules (`jura_pg_data`), and 384-d chunk vectors (`jura_qdrant_data`).

---

## 2. Complete Feature Inventory

### 2.1 Authentication & User Management
| Capability | Status | Evidence & Notes |
|---|---|---|
| User Registration | **Implemented** | `POST /api/auth/register` -> `AuthController.register` -> `AuthService.register`. Normalizes email, checks duplicate email/phone, hashes password with `BCryptPasswordEncoder`, assigns role `"USER"`, returns `201` + `AuthResponse` (JWT + `UserResponse`). |
| User Login | **Implemented** | `POST /api/auth/login` -> `AuthController.login` -> `AuthService.login`. Authenticates via `AuthenticationManager`, returns `200` + `AuthResponse`. |
| JWT Validation & Expiry | **Implemented** | `JwtService` (HMAC-SHA, `app.jwt.expiration-ms` default `86400000` / 24h, optional `issuer`/`audience` mandatory in `prod`). `JwtAuthenticationFilter` parses `Bearer` token. |
| Current User Profile | **Implemented** | `GET /api/users/me` -> `UserController.getCurrentUser` -> `UserService.getCurrentUser` -> `UserResponse` (`email`, `name`, `phNo`, `role`, `createdAt`). |
| Roles & Authorization | **Implemented (Single Role)** | Only `"USER"` is assigned (`AuthService.java:53`). No `ADMIN` role or admin endpoints exist. |
| Rate Limiting | **Implemented (Single-Host)** | `RateLimitFilter` limits `/api/auth/**` (20/min) and `POST /api/queries` + `POST /api/chat/sessions/*/messages` (30/min), bounded to `10000` buckets (`429`). |
| Logout / Refresh Token / Profile Edit / Password Reset | **Not Implemented** | No `/api/auth/logout`, `/api/auth/refresh`, `PATCH /api/users/me`, or password-reset endpoints exist. |

### 2.2 Legal Research Functionality (`/api/queries`)
| Capability | Status | Evidence & Notes |
|---|---|---|
| Submit Legal Research Query | **Implemented** | `POST /api/queries` -> `QueryController.submitQuery` -> `QueryOrchestrationService.submitQuery`. |
| Date Facts & Preferred Date Role | **Implemented** | `SubmitQueryRequest.dateFacts` (`Map<DateRole, LocalDate>`) and `preferredDateRole` (`DateRole`). Valid `DateRole` values: `TRANSACTION_DATE`, `CAUSE_OF_ACTION_DATE`, `FILING_DATE`, `PROCEEDINGS_COMMENCEMENT_DATE`, `QUERY_REFERENCE_DATE`, `AMENDMENT_DATE`, `PUBLICATION_DATE`, `COMMENCEMENT_EFFECTIVE_DATE`, `REPEAL_DATE`. |
| Corpus Release Selection | **Partial** | `SubmitQueryRequest.corpusReleaseId` (optional UUID; defaults to latest `PUBLISHED` release via `QueryPersistenceService.resolvePublishedRelease`). **No public `GET /api/corpus-releases` endpoint exists** to list releases. |
| Temporal Applicability & Audit | **Implemented** | `TemporalApplicabilityService` + `TemporalRuleEngine` evaluate approved rules and emit `TemporalAuditTrace` (eligible/excluded versions, missing facts, conflicts, uncertainty). |
| Hybrid Retrieval & Relation Expansion | **Implemented (Config-Dependent)** | Python `HybridRetriever` combines Qdrant semantic search, PostgreSQL FTS, separate exact identifier matching, RRF (`RRF_K=60`), and 1-hop verified relation expansion (controlled by `HYBRID_RETRIEVAL_ENABLED` / `RELATION_EXPANSION_ENABLED`). |
| Evidence-Grounded Generation & Validation | **Implemented (LLM Config-Dependent)** | `BasicRagService` + `claim_validator.py` + Java `GroundingValidationService` verify claim evidence IDs belong to current query, release, and eligible versions, and verify verbatim quotations. Requires `LLM_PROVIDER` (`gemini`/`openai`/`anthropic`/`ollama`) when generating answers; defaults to `none` in `.env.example`. |
| Abstention & Terminal Statuses | **Implemented** | `QueryStatus`: `PENDING`, `PROCESSING`, `ANSWERED`, `PARTIAL`, `NEEDS_FACTS`, `TEMPORAL_UNCERTAIN`, `TEMPORAL_NON_APPLICABLE`, `CONFLICT`, `INSUFFICIENT_EVIDENCE`, `OUT_OF_SCOPE`, `ANSWER_WITHHELD`, `FAILED`. |

### 2.3 Query Management & History
- **Implemented:** `GET /api/queries` (returns all queries for the authenticated user ordered by `createdAt DESC`), `GET /api/queries/{queryId}` (returns full `LegalQueryResponse` after verifying `entity.getUser().getEmail().equalsIgnoreCase(userEmail)`).
- **Not Implemented:** Pagination, search/filtering/sorting parameters on `GET /api/queries`, query rename, query delete, or result export endpoints.

### 2.4 Evidence, Citations, Bookmarks & Legal Items
- **Evidence & Citations:** `LegalQueryResponse` exposes `directAnswer`, `claims` (`RagClaimDto[]` with `validation_status`, `support_classification`, `citation_references`, `quotation_references`), `citations` (`CitationDto[]` with authoritative DB metadata: `instrument_name`, `instrument_type`, `section_number`, `provision_title`, `provision_version_id`, `provision_version_number`, `document_id`, `source_document_title`, `page_start`, `page_end`, `official_source_url`, `corpus_release_id`), `validationSummary`, `temporalAuditTrace`, `retrievalTrace`, and `response.evidence` (`RagEvidenceDto[]`).
- **Legal Reference Items (`/api/legal-items`):** Paginated `GET /api/legal-items` (`type`, `year`, `source`, `query`, `page`, `size`, `sortBy`, `direction`) and `GET /api/legal-items/{id}` backed by `legal_items` table (`V2__seed_legal_items.sql`).
- **Bookmarks (`/api/bookmarks`):** Users can bookmark **`LegalItem` records only** (composite key `(email, legalItemId)`), NOT `LegalQuery` or `Provision`. Supports `GET /api/bookmarks`, `POST /api/bookmarks`, `PATCH /api/bookmarks/{legalItemId}`, `DELETE /api/bookmarks/{legalItemId}`.
- **Legacy Chat Sessions (`/api/chat`):** `ChatController` / `ChatService` exist, **but `ChatService.sendMessage` does NOT run `TemporalApplicabilityService` or `GroundingValidationService`** (`ChatService.java:134-143`). The frontend must use `/api/queries` for legal research, not `/api/chat`.

---

## 3. Public API Reference & Mismatch Detection

### 3.1 Public Endpoints Summary
| Method | Endpoint | Auth | Request DTO | Response DTO | Errors |
|---|---|---|---|---|---|
| `POST` | `/api/auth/register` | Public (Rate-limited) | `RegisterRequest` (`email`, `password` min 6, `name`, `phoneNumber` optional) | `201` `AuthResponse` (`token`, `tokenType`, `expiresIn`, `user`) | `400`, `409`, `429` |
| `POST` | `/api/auth/login` | Public (Rate-limited) | `LoginRequest` (`email`, `password`) | `200` `AuthResponse` | `400`, `401`, `429` |
| `GET` | `/api/users/me` | Bearer JWT | — | `200` `UserResponse` (`email`, `name`, `phNo`, `role`, `createdAt`) | `401`/`403` |
| `POST` | `/api/queries` | Bearer JWT (Rate-limited) | `SubmitQueryRequest` | `200` `LegalQueryResponse` | `400`, `401`/`403`, `429`, `502`, `503` |
| `GET` | `/api/queries` | Bearer JWT | — | `200` `List<LegalQueryResponse>` | `401`/`403` |
| `GET` | `/api/queries/{queryId}` | Bearer JWT (Owner) | Path `UUID` | `200` `LegalQueryResponse` | `401`/`403`, `404` |
| `GET` | `/api/legal-items` | Bearer JWT | Query params (`type`, `year`, `source`, `query`, `page`, `size`, `sortBy`, `direction`) | `200` `PageResponse<LegalItemResponse>` | `401`/`403` |
| `GET` | `/api/legal-items/{id}` | Bearer JWT | Path `UUID` | `200` `LegalItemResponse` | `401`/`403`, `404` |
| `GET` | `/api/bookmarks` | Bearer JWT | — | `200` `List<BookmarkResponse>` | `401`/`403` |
| `POST` | `/api/bookmarks` | Bearer JWT | `CreateBookmarkRequest` (`legalItemId`, `note`) | `201` `BookmarkResponse` | `400`, `404`, `409` |
| `PATCH` | `/api/bookmarks/{legalItemId}` | Bearer JWT (Owner) | `UpdateBookmarkRequest` (`note`) | `200` `BookmarkResponse` | `404` |
| `DELETE` | `/api/bookmarks/{legalItemId}` | Bearer JWT (Owner) | Path `UUID` | `204` | `404` |
| `GET` | `/api/health` | Public | — | `200` `{status, service, timestamp}` | — |
| `GET` | `/api/ready` | Public | — | `200` / `503` `{status, ready, service, timestamp, components}` | `503` |

*(Internal-only endpoints `/api/internal/chunks/{hydrate,register,search,relations/expand}` on Java and `POST /rag/query` on Python require `X-Internal-Token` and are never called by the frontend.)*

### 3.2 Documentation Mismatches Detected (Actual Code Is Authoritative)
Earlier [FRONTEND_API_INTEGRATION.md](file:///d:/Python%20Files/jura/JuRA/docs/FRONTEND_API_INTEGRATION.md) contained three mismatches vs actual Java DTOs/enums:
1. **`UserResponse.phNo` vs `phoneNumber`:** `UserResponse.java:18` serializes `"phNo"`, whereas `RegisterRequest.java:29` accepts `"phoneNumber"` (with aliases `phone`, `phNo`, `ph_no`).
2. **`DateRole` enum values:** Actual `DateRole.java:10-20` defines `TRANSACTION_DATE`, `CAUSE_OF_ACTION_DATE`, `FILING_DATE`, `PROCEEDINGS_COMMENCEMENT_DATE`, `QUERY_REFERENCE_DATE`, `AMENDMENT_DATE`, `PUBLICATION_DATE`, `COMMENCEMENT_EFFECTIVE_DATE`, `REPEAL_DATE` (NOT `EVENT_DATE`, `OFFENSE_DATE`, `CONTRACT_DATE`, etc.).
3. **`QueryStatus` enum values:** Actual `QueryStatus.java:3-16` defines `PARTIAL` and `ANSWER_WITHHELD` (NOT `PARTIAL_EVIDENCE`, which is only mapped internally in `QueryPersistenceService.mapPythonStatus`).

---

## 4. User Workflows (A–H) & Recommended Frontend Sitemap

- **Workflow A (Register) & B (Login):** `/register` / `/login` -> client validation -> `POST /api/auth/register` or `/login` -> store JWT in memory/sessionStorage -> redirect to `/research`. On `401`/`403` expired token, clear token and redirect to `/login`.
- **Workflow C (Submit Legal Research Query):** `/research` -> enter `query` (1–2000 chars), optional `dateFacts` (`DateRole` + `YYYY-MM-DD`), optional `preferredDateRole`, optional `proceedingType`/`jurisdiction`/`topK` -> `POST /api/queries` -> synchronous loading state (backend orchestrates `PENDING` -> `PROCESSING` -> terminal `LegalQueryResponse`).
- **Workflow D (Review Answer) & E (Investigate Citation):** Inspect `status`/`answerStatus`, `directAnswer`, `disclaimer`, `claims` (`validation_status`, `support_classification`, `quotation_references`), `citations`, `evidence` drawer (`RagEvidenceDto` full text + `page_start`/`page_end` + `official_source_url`), `temporalAuditTrace`, `missingInformation`, and `conflicts`. *(Limitation: no standalone provision-version endpoint exists; evidence/citation details are inspected in-place from the `LegalQueryResponse` payload).*
- **Workflow F (Query History):** `/history` (`GET /api/queries`) -> select item -> `/history/:queryId` (`GET /api/queries/{queryId}`). Client-side search/filter only; no delete/rename/server-pagination.
- **Workflow G (Bookmarks & Legal Reference Explorer):** `/library` (`GET /api/legal-items`) + `/bookmarks` (`GET /api/bookmarks`, add/edit note/delete).
- **Workflow H (Errors & Recovery):** Handle `400` field `validationErrors`, `401`/`403`, `429` (`Retry-After: 60`), `502`/`503` (Python/DB unavailable), and legal abstention statuses (`NEEDS_FACTS`, `TEMPORAL_UNCERTAIN`, `TEMPORAL_NON_APPLICABLE`, `CONFLICT`, `INSUFFICIENT_EVIDENCE`, `OUT_OF_SCOPE`, `ANSWER_WITHHELD`).

**Recommended Sitemap (Frontend Route Suggestions):**
`/login`, `/register`, `/research` (primary workspace + `/research/:queryId` or `/history/:queryId`), `/history`, `/library`, `/bookmarks`, `/profile`. *(No separate `/dashboard` page is recommended because no analytics, usage-count, or recent-activity summary APIs exist.)*

---

## 5. Feature Gap & Risk Register

| Feature | Current Status | Evidence in Code | Frontend Impact | Backend Change Required? | Priority |
|---|---|---|---|---|---|
| Corpus Release Selector | Missing list API | No `CorpusReleaseController`; `QueryPersistenceService.resolvePublishedRelease` defaults to latest `PUBLISHED` | Cannot show release dropdown; must omit `corpusReleaseId` | Optional (`GET /api/corpus-releases`) | Low (Workaround exists) |
| Query History Pagination / Delete / Rename | Missing | `QueryController.getUserQueries` returns `List<LegalQueryResponse>` | Large histories load all at once; no delete/rename buttons | Yes (if needed) | Medium |
| Refresh Token / Server Logout | Missing | `AuthController` has only `/register`, `/login` | Client-side logout only; re-login after 24h | Optional | Low |
| `UserResponse.phNo` vs `RegisterRequest.phoneNumber` | Naming asymmetry | `UserResponse.java:18`, `RegisterRequest.java:29` | TypeScript types must map both exact names | No | Blocker (Type safety) |
| Legacy `/api/chat` vs `/api/queries` | Legacy lacks temporal/grounding | `ChatService.java:134-143` vs `QueryOrchestrationService.java` | Frontend must use `/api/queries` exclusively | No | Blocker (Correctness) |
| Query Bookmarks | Unsupported | `Bookmark.java` / `BookmarkService.java` link only to `LegalItem` | Bookmark UI applies only to Legal Reference Library items | Yes (if query bookmarks desired) | Low |
