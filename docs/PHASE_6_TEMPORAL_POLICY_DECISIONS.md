# Phase 6 — Legal Temporal Applicability Policy Decisions

**Status:** **PENDING DOMAIN APPROVAL**  
**Owner:** Legal Domain / Product Owner  
**Architecture Invariant:** Java owns all legal temporal applicability decisions; Python and the LLM must never independently decide which legal version applies.

---

## 1. Existing Approved Repository Rules

1. **Half-open validity interval `[valid_from, valid_to)`:**
   - Enforced in `ProvisionVersion.validateIntervalAndVersion()` (`backend/src/main/java/com/jura/jura_backend/entity/ProvisionVersion.java#L113-L116`) and PostgreSQL constraint `CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from < valid_to)` (`backend/src/main/resources/db/migration/V3__legal_corpus_schema.sql#L83`).
   - When both dates are known: `asOfDate` equal to `valid_from` is **included**; `asOfDate` equal to `valid_to` is **excluded**.
2. **Unknown dates stored as `NULL`:**
   - Documented in `backend/src/main/resources/db/migration/V4__seed_consumer_protection_corpus.sql#L229`: `-- 4. Provision Versions (half-open intervals [valid_from, valid_to); unknown dates remain NULL)`.
3. **Corpus release scoping:**
   - Queries run exclusively against a `PUBLISHED` `CorpusRelease`, and Java resolves `eligible_provision_version_ids` from `ReleaseProvisionRepository.findByCorpusReleaseId(releaseId)` (`QueryPersistenceService.java#L57-L61`).

---

## 2. Unresolved Domain Decision Table

| Decision | Existing behavior | Required decision | Available options | Risk |
|---|---|---|---|---|
| **1. `valid_from` is `NULL`** | Stored as `NULL` for unknown commencement date; not filtered by date | **PENDING DOMAIN APPROVAL:** How to treat unknown `valid_from` when `asOfDate` is specified | (a) Exclude fail-closed; (b) Include with explicit unverified-date warning; (c) Require curation before publishing | Including may surface pre-commencement law; excluding may hide valid provisions |
| **2. `valid_to` is `NULL`** | Stored as `NULL` for unknown end date or still-in-force provisions; not filtered by date | **PENDING DOMAIN APPROVAL:** Distinguish "currently open-ended (`IN_FORCE`)" from "unknown end date" | (a) Allow `valid_to IS NULL` only when `legal_status = IN_FORCE`; (b) Exclude all `valid_to IS NULL`; (c) Add explicit `open_ended` boolean column | Treating `NULL` as unlimited risks surfacing repealed/superseded versions |
| **3. `UNKNOWN` legal status** | Enum value exists in `LegalStatus.java`; not filtered | **PENDING DOMAIN APPROVAL:** Whether `UNKNOWN` is ever eligible | (a) Exclude fail-closed (recommended); (b) Include with warning | Surfacing unverified/unknown legal status misleads legal research |
| **4. Eligible `LegalStatus` values** | Enum defines `IN_FORCE`, `TRANSITIONAL`, `REPEALED`, `OMITTED`, `SUBSTITUTED`, `HISTORICAL`, `UNKNOWN` | **PENDING DOMAIN APPROVAL:** Which statuses are eligible for current vs. historical `asOfDate` queries | (a) Current: `{IN_FORCE, TRANSITIONAL}` only; (b) Historical: any status whose `[valid_from, valid_to)` covers `asOfDate` | Returning `REPEALED`/`OMITTED` as current law is a severe legal defect |
| **5. Treatment of each `LegalStatus`** | Not differentiated in `QueryPersistenceService` | **PENDING DOMAIN APPROVAL:** Per-status applicability rules for `IN_FORCE`, `TRANSITIONAL`, `REPEALED`, `OMITTED`, `SUBSTITUTED`, `HISTORICAL`, `UNKNOWN` | Define explicit applicability matrix per status | Misclassifying transitional or substituted provisions |
| **6. Missing `asOfDate`** | `SubmitQueryRequest` has no `asOfDate` field; selects all versions in `PUBLISHED` release | **PENDING DOMAIN APPROVAL:** Behavior when client omits `asOfDate` | (a) Require explicit `asOfDate`; (b) Documented default to `LocalDate.now(ZoneOffset.UTC)` for current-law mode; (c) Release-level retrieval without temporal claim | Silent `LocalDate.now()` without documentation violates temporal transparency |
| **7. Overlapping validity periods** | Not checked across `ProvisionVersion`s of the same `Provision` | **PENDING DOMAIN APPROVAL:** How to handle >1 eligible version for one `Provision` on `asOfDate` | (a) Return all matching + surface conflict/ambiguity; (b) Fail closed; (c) Prefer highest `version_number` | Returning stale alongside amended version without warning |
| **8. Gaps between validity periods** | Allowed by schema | **PENDING DOMAIN APPROVAL:** Behavior when `asOfDate` falls in a gap (0 versions match) | Return `INSUFFICIENT_EVIDENCE` / `OUT_OF_SCOPE` (fail closed) | Falling back to nearest version would misstate law |
| **9. Amendments and substitutions** | `amendment_note` text field exists; no automated supersession link | **PENDING DOMAIN APPROVAL:** Whether `SUBSTITUTED` is excluded once replacement version is `IN_FORCE` | Require explicit `valid_to` on substituted version or supersession rule | Presenting both old and new text as simultaneously in force |
| **10. Historical vs. current-law queries** | Both use the same `PUBLISHED` release query path | **PENDING DOMAIN APPROVAL:** Whether historical queries require explicit `asOfDate` and distinct disclaimer | Separate `CURRENT` vs `HISTORICAL (asOfDate)` query modes | Users mistaking historical law for current law |

---

## 3. Proposed Implementation Design (Unactivated)

Once the table above is approved:
1. Add `asOfDate` (`LocalDate`) to `SubmitQueryRequest` and `legal_queries` (`V7` migration).
2. Implement `LegalApplicabilityService` in Java to filter `ReleaseProvision`s for the selected `PUBLISHED` `CorpusRelease` using the approved `[valid_from, valid_to)` and `LegalStatus` rules.
3. Pass only the resulting `eligibleProvisionVersionIds` to Python (`[]` -> fail closed with `INSUFFICIENT_EVIDENCE`).
4. Preserve `asOfDate` and eligibility metadata in `LegalQueryResponse`.
