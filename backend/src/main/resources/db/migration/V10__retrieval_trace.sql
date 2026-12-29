-- Phase 8: Persistent hybrid/relation-aware retrieval trace and composite lookup index

ALTER TABLE legal_queries
    ADD COLUMN IF NOT EXISTS retrieval_trace JSONB;

CREATE INDEX IF NOT EXISTS idx_legal_chunks_release_prov_ver
    ON legal_chunks (corpus_release_id, provision_id, provision_version_id);
