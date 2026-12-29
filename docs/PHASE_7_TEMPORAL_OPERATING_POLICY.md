# JuRA — Phase 7 Temporal Operating Policy (MVP)

**Constraint Status:** **NO LEGAL DOMAIN EXPERT VALIDATION AVAILABLE**  
All temporal rules in JuRA remain **unverified** (`REVIEW_PENDING`) until reviewed by a qualified legal domain expert (law professor, practicing advocate, or legal researcher). The technical engine may be developed, but its legal applicability outputs must not be claimed as legally validated.

---

## 1. Non-Negotiable Operating Constraints
- Do **not** claim that JuRA's temporal rules are legally validated.
- Do **not** invent amendment transition rules, commencement dates, repeal dates, or `LegalStatus` eligibility rules.
- Do **not** assume the latest provision version is applicable.
- Do **not** treat an unknown (`NULL`) date as a known or unlimited date.
- Do **not** silently convert model-suggested facts into verified facts.

---

## 2. MVP Temporal Operating Decisions

### A. Distinct Date Roles (Never Interchangeable)
Maintain separate fields and semantics for:
1. Transaction date
2. Cause-of-action date
3. Filing date
4. Proceedings commencement date
5. Amendment date
6. Publication date
7. Commencement / effective date
8. Repeal date
9. Query reference date (`asOfDate`)

### B. Missing `asOfDate`
- Never silently default `asOfDate` to the current date (`LocalDate.now()`).
- If the applicable legal date cannot be determined without additional facts, return `NEEDS_FACTS` and identify the missing event date.
- Queries answered without temporal selection must not claim that a particular provision version is legally applicable.
- Preserve the distinction between current-law queries and historical-event queries.

### C. Unknown Validity Dates (`[valid_from, valid_to)`)
- Preserve the half-open interval `[valid_from, valid_to)` (`ProvisionVersion.java#L113-L116`, `V3__legal_corpus_schema.sql#L83`).
- Do **not** assume `NULL` has a universal meaning. Distinguish:
  - Explicitly open-ended validity
  - Unknown start date
  - Unknown end date
  - Missing metadata
- **Schema limitation:** Currently `provision_versions.valid_from` and `valid_to` use `NULL` to represent unknown dates (`V4__seed_consumer_protection_corpus.sql#L229`). Until an explicit discriminator (e.g., `is_open_ended`) is added and curated, do not infer meaning from `NULL`. When an unknown date affects applicability, return uncertainty or `NEEDS_FACTS`.

### D. `LegalStatus`
- Do **not** create a universal eligibility mapping for `IN_FORCE`, `TRANSITIONAL`, `REPEALED`, `OMITTED`, `SUBSTITUTED`, `HISTORICAL`, or `UNKNOWN`.
- A status enum alone does not establish relevance to a historical or current query; reviewed temporal rules are required.

### E. Amendments and Conflicting Rules
- Amendment date != commencement date; publication date != effective date; repeal date != uniform transition date for existing proceedings.
- Do **not** assume supersession without reviewed metadata, and do **not** silently resolve conflicting temporal rules.
- Mark every unreviewed legal rule **`REVIEW_PENDING`** (never legally verified).

---

## 3. Legal Rule Provenance & Schema Gap (`date_rules` in `V3`)

`V3__legal_corpus_schema.sql` (`date_rules`, lines 123–140) currently records:
- `id`, `instrument_id`, `provision_version_id`, `source_document_id`, `rule_type`, `effective_date`, `publication_date`, `description`, `verification_status`, `created_at`.

**Missing provenance fields required for Phase 7:**
- Source provision (`provision_id`) and source page/paragraph (`source_location`)
- Relevant date role (`date_role`)
- Effective interval end (`effective_to`)
- Review status (`REVIEW_PENDING` / `APPROVED` / `REJECTED`), `reviewed_by`, `reviewed_at`, and confidence/verification metadata.

**Proposed future migration (do not apply until Phase 7 implementation):**
- `V7__temporal_rule_provenance.sql` adding nullable `provision_id`, `source_location`, `date_role`, `effective_to`, `review_status` (default `'REVIEW_PENDING'`), `reviewed_by`, `reviewed_at`, and `confidence_note` to `date_rules`, plus an explicit `is_open_ended` flag on `provision_versions` if needed.
- Only `APPROVED` rules may establish definitive applicability; `REVIEW_PENDING` rules may be inspected/reported with explicit unverified status only.
