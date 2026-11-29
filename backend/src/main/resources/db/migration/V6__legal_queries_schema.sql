-- Phase 6: Persistent legal query lifecycle and orchestration tracking

CREATE TABLE IF NOT EXISTS legal_queries (
    id UUID PRIMARY KEY,
    user_email VARCHAR(255) NOT NULL,
    corpus_release_id UUID NOT NULL,
    correlation_id VARCHAR(64) NOT NULL,
    original_query TEXT NOT NULL,
    status VARCHAR(32) NOT NULL,
    final_response JSONB,
    error_code VARCHAR(64),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL,
    processing_started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT fk_legal_queries_user FOREIGN KEY (user_email) REFERENCES users (email) ON DELETE CASCADE,
    CONSTRAINT fk_legal_queries_release FOREIGN KEY (corpus_release_id) REFERENCES corpus_releases (id)
);

CREATE INDEX IF NOT EXISTS idx_legal_queries_user_created ON legal_queries (user_email, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_legal_queries_status ON legal_queries (status);
CREATE INDEX IF NOT EXISTS idx_legal_queries_release ON legal_queries (corpus_release_id);
