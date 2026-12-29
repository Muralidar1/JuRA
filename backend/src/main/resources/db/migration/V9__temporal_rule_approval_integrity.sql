-- Phase 7 Final Reliability Corrections: Enforce approval metadata integrity on APPROVED date_rules

ALTER TABLE date_rules
    DROP CONSTRAINT IF EXISTS chk_date_rules_approved_metadata;

ALTER TABLE date_rules
    ADD CONSTRAINT chk_date_rules_approved_metadata
        CHECK (
            review_status <> 'APPROVED'
            OR (reviewed_by IS NOT NULL AND btrim(reviewed_by) <> '' AND reviewed_at IS NOT NULL)
        );
