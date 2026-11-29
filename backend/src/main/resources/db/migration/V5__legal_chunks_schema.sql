-- Authoritative Java/PostgreSQL storage for Phase 3/4 legal chunks and FTS representation

CREATE TABLE IF NOT EXISTS legal_chunks (
    id                      UUID PRIMARY KEY,
    chunk_id                VARCHAR(64) NOT NULL UNIQUE,
    qdrant_point_id         UUID NOT NULL UNIQUE,

    instrument_id           UUID NOT NULL,
    provision_id            UUID NOT NULL,
    provision_version_id    UUID NOT NULL,
    source_document_id      UUID NOT NULL,
    corpus_release_id       UUID NOT NULL,

    unit_type               VARCHAR(30) NOT NULL,
    chapter                 VARCHAR(255),
    section_or_rule         VARCHAR(150),
    heading                 VARCHAR(500),
    subsections             JSONB NOT NULL DEFAULT '[]'::jsonb,
    page_start              INT NOT NULL,
    page_end                INT NOT NULL,

    chunk_index             INT NOT NULL,
    total_chunks_in_unit    INT NOT NULL,
    chunk_text              TEXT NOT NULL,
    parsed_confidently      BOOLEAN NOT NULL DEFAULT TRUE,

    search_vector           TSVECTOR GENERATED ALWAYS AS (
                                setweight(to_tsvector('english', coalesce(section_or_rule, '')), 'A') ||
                                setweight(to_tsvector('english', coalesce(heading, '')), 'A') ||
                                setweight(to_tsvector('english', coalesce(chunk_text, '')), 'B')
                            ) STORED,

    created_at              TIMESTAMPTZ NOT NULL,
    updated_at              TIMESTAMPTZ NOT NULL,

    CONSTRAINT chk_legal_chunks_page_range
        CHECK (page_start >= 1 AND page_end >= page_start),
    CONSTRAINT chk_legal_chunks_index_bounds
        CHECK (chunk_index >= 0 AND total_chunks_in_unit >= 1 AND chunk_index < total_chunks_in_unit),
    CONSTRAINT uq_legal_chunks_release_ver_unit_idx
        UNIQUE (corpus_release_id, provision_version_id, unit_type, section_or_rule, chunk_index),

    CONSTRAINT fk_legal_chunks_instrument
        FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE RESTRICT,
    CONSTRAINT fk_legal_chunks_provision
        FOREIGN KEY (provision_id) REFERENCES provisions (id) ON DELETE RESTRICT,
    CONSTRAINT fk_legal_chunks_provision_version
        FOREIGN KEY (provision_version_id) REFERENCES provision_versions (id) ON DELETE RESTRICT,
    CONSTRAINT fk_legal_chunks_source_doc
        FOREIGN KEY (source_document_id) REFERENCES source_documents (id) ON DELETE RESTRICT,
    CONSTRAINT fk_legal_chunks_corpus_release
        FOREIGN KEY (corpus_release_id) REFERENCES corpus_releases (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_legal_chunks_release ON legal_chunks (corpus_release_id);
CREATE INDEX IF NOT EXISTS idx_legal_chunks_prov_ver ON legal_chunks (provision_version_id);
CREATE INDEX IF NOT EXISTS idx_legal_chunks_doc_release ON legal_chunks (corpus_release_id, source_document_id);
CREATE INDEX IF NOT EXISTS idx_legal_chunks_search_vector ON legal_chunks USING GIN (search_vector);
