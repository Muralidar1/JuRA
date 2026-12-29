# JuRA — Google Stitch AI Design Brief (Copy-Ready)

> **Usage:** Copy this entire document into Google Stitch AI to generate UI/UX mockups for JuRA. It reflects **only** capabilities actually implemented in the JuRA backend.

---

## 1. Product Description
**JuRA (Juristic Retrieval-Augmented Intelligence)** is a serious, evidence-grounded legal research workspace for Indian law (currently seeded with Indian Consumer Protection statutes, rules, and Supreme Court precedent).
- **Target Users:** Legal researchers, law students, and practitioners verifying statutory applicability across dates and inspecting verbatim statutory citations.
- **Core Problem Solved:** Standard AI chatbots hallucinate citations and ignore whether an Act or amendment was in force on a specific transaction or filing date. JuRA evaluates **temporal applicability** first, retrieves **grounded statutory/judicial chunks**, validates **every claim and verbatim quotation** against retrieved evidence, and **abstains** (`NEEDS_FACTS`, `TEMPORAL_UNCERTAIN`, `CONFLICT`, `INSUFFICIENT_EVIDENCE`) when evidence or dates are missing.
- **Legal Research vs. Legal Advice:** JuRA is a legal research tool, **not** a lawyer and **never** provides legal advice. Every answer must prominently display the system disclaimer and clearly separate verified claims from unverified/missing information.

## 2. User Roles
- **Authenticated Researcher (`USER`):** The only implemented role. Can register, log in, submit legal research queries with date facts, view their own query history and detailed audit traces, browse the legal reference library, manage personal bookmarks on reference items, and view their profile. No admin UI or multi-role workflows exist.

## 3. Sitemap & Navigation Hierarchy
Use a **left-sidebar application shell** (collapsible on tablet/mobile) for authenticated routes, plus clean centered auth cards for public routes:
1. **Login** (`/login` — Public)
2. **Register** (`/register` — Public)
3. **Legal Research Workspace** (`/research` — Primary authenticated home; also `/history/:queryId` for inspecting a saved result)
4. **Query History** (`/history` — Authenticated)
5. **Legal Reference Library** (`/library` — Authenticated)
6. **Bookmarks** (`/bookmarks` — Authenticated)
7. **Profile & System Status** (`/profile` — Authenticated)

*(Do NOT create a separate Analytics Dashboard—no usage statistics or analytics APIs exist.)*

## 4. Page-by-Page Design Instructions

### Page 1: Login (`/login`) & Page 2: Register (`/register`)
- **Purpose:** Authenticate or create a `USER` account.
- **Layout:** Centered single-column card (`max-width: 440px`) on a calm slate-ivory background with JuRA wordmark and "Legal Research Workspace — Not Legal Advice" subtitle.
- **Fields:**
  - Login: `Email`, `Password`, `Sign In` button, link to `/register`.
  - Register: `Full Name`, `Email`, `Phone Number (optional)`, `Password (min 6 chars)`, `Create Account` button, link to `/login`.
- **States:** Inline field validation errors, `401` invalid credentials banner, `409` duplicate email/phone banner, `429` rate-limit cooldown banner.

### Page 3: Legal Research Workspace (`/research`) — Primary Screen
- **Layout (Desktop 2-Column Split; Single-Column Stacked on Mobile):**
  - **Left/Top Query Composer Panel:**
    - `Research Question` textarea (max 2000 chars, live character counter).
    - **Temporal Context & Case Facts (Expandable/Structured Card):**
      - Dynamic `Date Facts` rows: select `Date Role` (`Transaction Date`, `Cause of Action Date`, `Filing Date`, `Proceedings Commencement Date`, `Query Reference Date`, `Amendment Date`, `Publication Date`, `Commencement Effective Date`, `Repeal Date`) + `Date (YYYY-MM-DD)`.
      - Optional `Preferred Date Role` dropdown.
      - Optional `Proceeding Type`, `Jurisdiction`, `Document Type`, `Legal Status`, and `Top K (1–50)` in an "Advanced Filters" collapsible section.
    - Primary `Run Legal Research` CTA button.
  - **Right/Main Results & Verification Panel:**
    - **Status & Disclaimer Banner:** Prominent status badge (`ANSWERED`, `PARTIAL`, `NEEDS_FACTS`, `TEMPORAL_UNCERTAIN`, `TEMPORAL_NON_APPLICABLE`, `CONFLICT`, `INSUFFICIENT_EVIDENCE`, `OUT_OF_SCOPE`, `ANSWER_WITHHELD`, `FAILED`) + mandatory disclaimer text.
    - **Missing Facts / Uncertainty / Conflict Alert Box** (shown when applicable, listing `missingInformation` items or `conflicts`).
    - **Direct Answer Summary:** Clean editorial typography.
    - **Claim-by-Claim Verification Cards:** Each claim displays its statement, `validation_status` badge (`VALIDATED`, `PARTIALLY_SUPPORTED`, `UNSUPPORTED`, `INVALID_REFERENCE`, `INVALID_QUOTATION`, `CONTRADICTED`, `REQUIRES_REVIEW`), `confidence`, verbatim `quotation_references` highlighted in a blockquote, and clickable `citation_references` chips.
    - **Right-Side / Slide-Over Evidence & Temporal Audit Drawer:**
      - Tab 1: **Evidence & Citations** — Full chunk text (`RagEvidenceDto`), instrument name, section number, provision version, source document title, page range (`page_start`–`page_end`), `official_source_url` link (if present), and `retrieval_reason`.
      - Tab 2: **Temporal Audit** — Evaluated date facts, eligible vs. excluded provision versions, and rule provenance.
- **States:** Empty state ("Enter a legal question and optional case dates to begin"), synchronous loading skeleton with "Evaluating temporal applicability & retrieving grounded evidence...", error banner (`502`/`503`/`429`).

### Page 4: Query History (`/history` & `/history/:queryId`)
- **Purpose:** Browse previously submitted queries and reopen full grounded results.
- **Layout:** Top search/status filter bar (client-side filtering over loaded list), clean chronological table/list showing `originalQuery`, `status` badge, `createdAt`, and `View Result` action. Clicking opens `/history/:queryId` reusing the Research Results & Evidence/Temporal Audit view.
- **Constraint:** No delete, rename, export, or server-side pagination controls.

### Page 5: Legal Reference Library (`/library`) & Page 6: Bookmarks (`/bookmarks`)
- **Library (`/library`):** Paginated table/cards of `legal_items` with filter controls (`type`, `year`, `source`, `query` keyword, `sortBy`, `direction`), pagination bar (`pageNumber`, `totalPages`, `totalElements`), detail modal/drawer, and `Bookmark` button (with optional note).
- **Bookmarks (`/bookmarks`):** List of bookmarked legal items with inline `Edit Note` (`PATCH`) and `Remove Bookmark` (`DELETE`) actions.

### Page 7: Profile & System Status (`/profile`)
- **Purpose:** Display authenticated user info (`name`, `email`, `phNo`, `role`, `createdAt`) and live backend readiness indicator (`GET /api/ready`: Database, Python AI Engine, Qdrant). Includes client-side `Log Out` button (clears local JWT).

## 5. Visual Design Direction
- **Tone:** Authoritative, calm, high-contrast legal research workspace—like modern statutory research tools, **not** a casual chat bubble UI.
- **Color Palette:** Warm alabaster/slate background (`#F8FAFC`), crisp white cards (`#FFFFFF`), deep navy primary (`#0F172A` / `#1E3A5F`), muted slate borders (`#E2E8F0`), semantic status colors: Emerald (`VALIDATED`/`ANSWERED`), Amber (`PARTIAL`/`NEEDS_FACTS`/`TEMPORAL_UNCERTAIN`), Crimson (`CONFLICT`/`UNSUPPORTED`/`FAILED`).
- **Typography:** Clean sans-serif (`Inter`) for UI/controls/tables; high-legibility serif (`Source Serif 4` or `Merriweather`) or generous line-height (`1.65`) for statutory evidence text and verbatim quotations; monospace (`JetBrains Mono`) for section numbers, UUIDs, and timestamps.

## 6. Critical Design Constraints (Do NOT Invent)
Stitch **must NOT** invent:
- Corpus release dropdowns (no `GET /api/corpus-releases` API exists).
- Query delete, rename, or PDF export buttons.
- Usage analytics, charts, or dashboard KPIs.
- Password reset, profile editing, or token refresh flows.
- Inline PDF file viewers or document uploaders (only text chunks + `page_start`/`page_end` + optional `official_source_url` exist).
- Chat-bubble interfaces wired to `/api/chat` (research must use `/api/queries`).
