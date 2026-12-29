-- Phase 7.1: Temporal Rule Provenance & Explicit Open-Ended Validity Flag

ALTER TABLE date_rules
    ADD COLUMN IF NOT EXISTS provision_id UUID REFERENCES provisions(id),
    ADD COLUMN IF NOT EXISTS source_location VARCHAR(255),
    ADD COLUMN IF NOT EXISTS date_role VARCHAR(50),
    ADD COLUMN IF NOT EXISTS effective_to DATE,
    ADD COLUMN IF NOT EXISTS review_status VARCHAR(50) NOT NULL DEFAULT 'REVIEW_PENDING',
    ADD COLUMN IF NOT EXISTS reviewed_by VARCHAR(255),
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS confidence_note TEXT;

CREATE INDEX IF NOT EXISTS idx_date_rules_provision ON date_rules(provision_id);
CREATE INDEX IF NOT EXISTS idx_date_rules_review_status ON date_rules(review_status);

ALTER TABLE provision_versions
    ADD COLUMN IF NOT EXISTS is_open_ended BOOLEAN NOT NULL DEFAULT FALSE;
