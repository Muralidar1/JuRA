# JuRA — Frontend Implementation Specification (Antigravity Handoff)

> **Purpose:** Implementation blueprint for building the React frontend (Phase 11B) once the Google Stitch AI design is approved. All routes, TypeScript contracts, and interactions strictly match the existing Spring Boot backend (`backend/src/main/java/com/jura/jura_backend`).

---

## 1. Target Stack & Environment Setup
- **Stack:** React 18+, TypeScript (strict mode), Vite, Tailwind CSS, React Router v6+.
- **No Existing Frontend Code:** There is currently no `frontend/` directory in the repository; `docker-compose.yml` reserves port `5173` under `--profile frontend`.
- **Backend Base URL:** `VITE_API_BASE_URL` (default `http://localhost:8080`). CORS on Spring Boot allows `http://localhost:5173` and `http://localhost:3000` with `allowCredentials=true` and `X-Correlation-ID` header.

## 2. Application Routes & Protection
| Route | Access | Component / Page | Backend APIs Used |
|---|---|---|---|
| `/login` | Public (redirect to `/research` if authed) | LoginPage | `POST /api/auth/login` |
| `/register` | Public (redirect to `/research` if authed) | RegisterPage | `POST /api/auth/register` |
| `/research` | Protected (`USER`) | ResearchWorkspacePage | `POST /api/queries` |
| `/history` | Protected (`USER`) | QueryHistoryPage | `GET /api/queries` |
| `/history/:queryId` | Protected (`USER`) | QueryDetailPage | `GET /api/queries/{queryId}` |
| `/library` | Protected (`USER`) | LegalLibraryPage | `GET /api/legal-items`, `GET /api/legal-items/{id}`, `POST /api/bookmarks` |
| `/bookmarks` | Protected (`USER`) | BookmarksPage | `GET /api/bookmarks`, `PATCH /api/bookmarks/{legalItemId}`, `DELETE /api/bookmarks/{legalItemId}` |
| `/profile` | Protected (`USER`) | ProfilePage | `GET /api/users/me`, `GET /api/ready` |
| `/` | Redirect | — | Redirects to `/research` if authenticated, else `/login` |

## 3. Authentication & API Client Requirements
- **Token Storage:** Store `token` (`AuthResponse.token`) in `sessionStorage` (or memory + `sessionStorage`) along with `expiresIn`.
- **Request Headers:** Attach `Authorization: Bearer <token>` on all protected requests and a generated UUID `X-Correlation-ID` on every request (log/display `X-Correlation-ID` on error banners for supportability).
- **401 / 403 Handling:** On `401 Unauthorized` (or expired JWT `403` on `/api/users/me` / protected routes), clear stored auth state and redirect to `/login`.
- **Logout:** Client-side token removal + redirect to `/login` (no server logout/refresh endpoint exists).
- **Rate Limiting (`429`):** Parse `Retry-After` header (60s) and `ApiErrorResponse.message`, disable submit temporarily, and show cooldown notice.

## 4. Authoritative TypeScript Data Contracts
Must match exact Java DTO JSON field names (note `phNo` in `UserResponse` vs `phoneNumber` in `RegisterRequest`, and snake_case `@JsonProperty` fields inside `RagClaimDto`, `CitationDto`, `QuotationReferenceDto`, `ValidationSummaryDto`, `RagEvidenceDto`):

```typescript
export type QueryStatus =
  | "PENDING" | "PROCESSING" | "ANSWERED" | "PARTIAL"
  | "NEEDS_FACTS" | "TEMPORAL_UNCERTAIN" | "TEMPORAL_NON_APPLICABLE"
  | "CONFLICT" | "INSUFFICIENT_EVIDENCE" | "OUT_OF_SCOPE"
  | "ANSWER_WITHHELD" | "FAILED";

export type DateRole =
  | "TRANSACTION_DATE" | "CAUSE_OF_ACTION_DATE" | "FILING_DATE"
  | "PROCEEDINGS_COMMENCEMENT_DATE" | "QUERY_REFERENCE_DATE"
  | "AMENDMENT_DATE" | "PUBLICATION_DATE"
  | "COMMENCEMENT_EFFECTIVE_DATE" | "REPEAL_DATE";

export interface UserResponse {
  email: string;
  name: string;
  phNo: string | null;
  role: string;
  createdAt: string;
}

export interface AuthResponse {
  token: string;
  tokenType: "Bearer";
  expiresIn: number; // seconds
  user: UserResponse;
}

export interface SubmitQueryRequest {
  query: string; // required, 1..2000 chars
  corpusReleaseId?: string; // UUID, omit to use backend default PUBLISHED release
  topK?: number; // 1..50, default 5
  minScore?: number; // -1.0..1.0
  documentType?: string;
  legalStatus?: string;
  dateFacts?: Partial<Record<DateRole, string>>; // YYYY-MM-DD
  preferredDateRole?: DateRole;
  proceedingType?: string;
  jurisdiction?: string;
  applyTemporalFiltering?: true; // omit or true; false is rejected by @AssertTrue
}

export interface CitationDto {
  evidence_id: string;
  instrument_name?: string;
  instrument_type?: string;
  section_number?: string;
  provision_title?: string;
  provision_version_id?: string;
  provision_version_number?: number;
  document_id?: string;
  source_document_title?: string;
  page_start?: number;
  page_end?: number;
  official_source_url?: string;
  corpus_release_id?: string;
}

export interface QuotationReferenceDto {
  evidence_id: string;
  quoted_text: string;
  start_offset?: number;
  end_offset?: number;
  quotation_validation_status?: string;
  validation_reason?: string;
}

export interface RagClaimDto {
  claim_id?: string;
  statement: string;
  evidence_ids: string[];
  unverified_evidence_ids: string[];
  confidence?: number;
  validation_status?: string;
  validation_reasons: string[];
  support_classification?: string;
  citation_references: CitationDto[];
  quotation_references: QuotationReferenceDto[];
  missing_required_provisions: string[];
}

export interface ApiErrorResponse {
  timestamp: string;
  status: number;
  error: string;
  message: string;
  path: string;
  validationErrors?: { field: string; rejectedValue: unknown; message: string }[];
}
```
*(Full `LegalQueryResponse`, `ValidationSummaryDto`, `RagEvidenceDto`, `LegalItemResponse`, `PageResponse<T>`, `BookmarkResponse` match [FRONTEND_API_INTEGRATION.md](file:///d:/Python%20Files/jura/JuRA/docs/FRONTEND_API_INTEGRATION.md).)*

## 5. Implementation Sequence & Acceptance Criteria
1. **Scaffold & Auth Shell:** Vite + React + TS + Tailwind + Router, `apiClient`, `AuthContext`, `ProtectedRoute`, `/login`, `/register`.
2. **App Shell & Profile/Health:** Responsive sidebar shell, `/profile` (`GET /api/users/me`, `GET /api/ready`).
3. **Legal Research Workspace (`/research`):** `QueryComposer` (with `DateRole` builder + `YYYY-MM-DD` validation), `ResultStatusBanner`, `ClaimsList`, `EvidenceDrawer` (tabbed Citations/Evidence + Temporal Audit), and error/abstention recovery states.
4. **Query History (`/history`, `/history/:queryId`):** List view with client-side filter + detail view reusing `ResearchResultView`.
5. **Library & Bookmarks (`/library`, `/bookmarks`):** Paginated `LegalItem` explorer + bookmark CRUD.
6. **Testing & Accessibility:**
   - Vitest + React Testing Library tests (mocking `apiClient`) for auth, `SubmitQueryRequest` validation, `429`/`503`/abstention states, and citation/evidence drawer interactions.
   - Keyboard-navigable drawers/modals, `aria-live` status updates, WCAG AA text contrast, and responsive verification at `1280px`, `768px`, and `375px`.
