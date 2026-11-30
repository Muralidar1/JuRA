-- Phase 7.7: Persistent temporal applicability audit trace on legal_queries

ALTER TABLE legal_queries
    ADD COLUMN IF NOT EXISTS temporal_audit_trace JSONB;
