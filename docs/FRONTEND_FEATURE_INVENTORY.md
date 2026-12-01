# JuRA — Frontend Feature Inventory (Phase 11A Handoff)

> **Purpose:** Maps planned frontend screens to **actually implemented** backend capabilities and explicitly flags missing backend APIs before Phase 11B UI development.

## 1. Ready-to-Build Frontend Features (Backed by Implemented APIs)
| Feature / Screen | Backend Endpoint(s) | Available Data / Capabilities |
|---|---|---|
| **Login & Registration** | `POST /api/auth/login`, `POST /api/auth/register` | Email/password auth, BCrypt, JWT `Bearer` token + `expiresIn` + `UserResponse`. |
| **User Profile / Session Check** | `GET /api/users/me` | Displays `email`, `name`, `role`, `phoneNumber`, `createdAt`. |
| **Legal Research Workspace** | `POST /api/queries` | Submits `query`, `dateFacts` (`DateRole -> YYYY-MM-DD`), `preferredDateRole`, `topK`, `minScore`, `documentType`, `legalStatus`, `proceedingType`, `jurisdiction`, optional `corpusReleaseId`. |
| **Answer & Claim Verification View** | `LegalQueryResponse` | Displays `status`/`answerStatus`, `directAnswer`, `disclaimer`, per-claim `validation_status`, `support_classification`, `quotation_references` (with char offsets), `validationSummary`. |
| **Citation & Evidence Inspector** | `LegalQueryResponse.citations`, `response.evidence` | Displays `instrument_name`, `instrument_type`, `section_number`, `provision_title`, `provision_version_id`, `provision_version_number`, `source_document_title`, `page_start`/`page_end`, `official_source_url`, `retrieval_reason`, `retrieval_origins`, `relation_type`. |
| **Temporal Audit & Missing Facts Panel** | `LegalQueryResponse.temporalAuditTrace`, `missingInformation` | Displays evaluated date facts, eligible/excluded provision versions, conflict/uncertainty reasons, and missing facts prompts. |
| **Query History List & Detail** | `GET /api/queries`, `GET /api/queries/{queryId}` | Lists user-owned queries and opens full persisted query response/traces. |
| **Legal Reference Explorer & Bookmarks** | `GET /api/legal-items`, `/api/bookmarks` | Paginated search/filter of `legal_items` and user bookmark CRUD. |
| **System Health Banner** | `GET /api/health`, `GET /api/ready` | Shows backend liveness and PostgreSQL/Python/Qdrant readiness. |

---

## 2. Missing Backend API Capabilities (Gaps for Planned UI)
The following endpoints/capabilities are **NOT currently implemented** in the Spring Boot backend:
1. **No Corpus Release Listing Endpoint:** There is no `GET /api/corpus-releases` controller/endpoint. A frontend release-selector dropdown cannot dynamically list available `corpusReleaseId`s without either omitting `corpusReleaseId` (using backend default) or adding a read-only `CorpusReleaseController` in a future phase.
2. **No Pagination on `GET /api/queries`:** `QueryController.getUserQueries` returns `List<LegalQueryResponse>` unpaginated; large query histories will return all rows at once.
3. **No Query Deletion / Renaming:** There is no `DELETE /api/queries/{queryId}` or `PATCH /api/queries/{queryId}` endpoint.
4. **No Token Refresh or Server-Side Logout:** Only stateless JWT issuance (`login`/`register`) is implemented; no `/api/auth/refresh` or `/api/auth/logout` endpoint exists.
5. **No Document Upload / Ingestion UI API:** Ingestion is CLI/script-driven (`python-ai-engine/scripts/ingest_documents.py`) and internal chunk registration (`/api/internal/chunks/**` is internal-only).
