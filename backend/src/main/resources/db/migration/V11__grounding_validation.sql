-- Phase 9: Evidence-grounded validation summary and validation timestamp on legal_queries
ALTER TABLE legal_queries
    ADD COLUMN IF NOT EXISTS validation_summary JSONB;

ALTER TABLE legal_queries
    ADD COLUMN IF NOT EXISTS validated_at TIMESTAMPTZ;
