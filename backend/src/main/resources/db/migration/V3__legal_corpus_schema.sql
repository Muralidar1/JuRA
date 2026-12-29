-- Phase 1: Temporal-Aware Legal Corpus and Data Model Schema

CREATE TABLE IF NOT EXISTS instruments (
    id UUID PRIMARY KEY,
    code VARCHAR(100) NOT NULL UNIQUE,
    title VARCHAR(500) NOT NULL,
    short_title VARCHAR(255),
    instrument_type VARCHAR(50) NOT NULL,
    jurisdiction VARCHAR(100) NOT NULL,
    enacted_date DATE,
    commencement_date DATE,
    repeal_date DATE,
    legal_status VARCHAR(50) NOT NULL,
    verification_status VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_instruments_type ON instruments (instrument_type);
CREATE INDEX IF NOT EXISTS idx_instruments_status ON instruments (legal_status);

CREATE TABLE IF NOT EXISTS source_documents (
    id UUID PRIMARY KEY,
    source_code VARCHAR(100) NOT NULL UNIQUE,
    instrument_id UUID,
    document_title VARCHAR(500) NOT NULL,
    document_type VARCHAR(50) NOT NULL,
    issuing_authority VARCHAR(255),
    official_source_url VARCHAR(1000),
    local_file_path VARCHAR(500),
    publication_date DATE,
    commencement_date DATE,
    version_status VARCHAR(50) NOT NULL,
    verification_status VARCHAR(50) NOT NULL,
    reviewer_notes TEXT,
    checksum_sha256 VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT fk_source_documents_instrument
        FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_source_documents_instrument ON source_documents (instrument_id);
CREATE INDEX IF NOT EXISTS idx_source_documents_verification ON source_documents (verification_status);

CREATE TABLE IF NOT EXISTS provisions (
    id UUID PRIMARY KEY,
    instrument_id UUID NOT NULL,
    provision_code VARCHAR(150) NOT NULL,
    provision_label VARCHAR(255) NOT NULL,
    heading VARCHAR(500),
    parent_provision_id UUID,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_provisions_instrument_code UNIQUE (instrument_id, provision_code),
    CONSTRAINT fk_provisions_instrument
        FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE CASCADE,
    CONSTRAINT fk_provisions_parent
        FOREIGN KEY (parent_provision_id) REFERENCES provisions (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_provisions_instrument ON provisions (instrument_id);
CREATE INDEX IF NOT EXISTS idx_provisions_parent ON provisions (parent_provision_id);

CREATE TABLE IF NOT EXISTS provision_versions (
    id UUID PRIMARY KEY,
    provision_id UUID NOT NULL,
    instrument_id UUID NOT NULL,
    source_document_id UUID NOT NULL,
    version_number INT NOT NULL,
    content_text TEXT NOT NULL,
    valid_from DATE,
    valid_to DATE,
    legal_status VARCHAR(50) NOT NULL,
    source_location VARCHAR(255),
    verification_status VARCHAR(50) NOT NULL,
    amendment_note TEXT,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_provision_versions_prov_ver UNIQUE (provision_id, version_number),
    CONSTRAINT chk_provision_versions_positive_ver CHECK (version_number >= 1),
    CONSTRAINT chk_provision_versions_half_open_interval
        CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from < valid_to),
    CONSTRAINT fk_provision_versions_provision
        FOREIGN KEY (provision_id) REFERENCES provisions (id) ON DELETE CASCADE,
    CONSTRAINT fk_provision_versions_instrument
        FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE CASCADE,
    CONSTRAINT fk_provision_versions_source_doc
        FOREIGN KEY (source_document_id) REFERENCES source_documents (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_provision_versions_provision ON provision_versions (provision_id);
CREATE INDEX IF NOT EXISTS idx_provision_versions_instrument ON provision_versions (instrument_id);
CREATE INDEX IF NOT EXISTS idx_provision_versions_dates ON provision_versions (valid_from, valid_to);
CREATE INDEX IF NOT EXISTS idx_provision_versions_status ON provision_versions (legal_status, verification_status);

CREATE TABLE IF NOT EXISTS provision_relations (
    id UUID PRIMARY KEY,
    source_provision_id UUID NOT NULL,
    target_provision_id UUID NOT NULL,
    source_version_id UUID,
    target_version_id UUID,
    relation_type VARCHAR(50) NOT NULL,
    notes TEXT,
    verification_status VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT chk_provision_relations_no_self_loop
        CHECK (source_provision_id <> target_provision_id),
    CONSTRAINT fk_provision_relations_source_prov
        FOREIGN KEY (source_provision_id) REFERENCES provisions (id) ON DELETE CASCADE,
    CONSTRAINT fk_provision_relations_target_prov
        FOREIGN KEY (target_provision_id) REFERENCES provisions (id) ON DELETE CASCADE,
    CONSTRAINT fk_provision_relations_source_ver
        FOREIGN KEY (source_version_id) REFERENCES provision_versions (id) ON DELETE SET NULL,
    CONSTRAINT fk_provision_relations_target_ver
        FOREIGN KEY (target_version_id) REFERENCES provision_versions (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_provision_relations_source ON provision_relations (source_provision_id);
CREATE INDEX IF NOT EXISTS idx_provision_relations_target ON provision_relations (target_provision_id);
CREATE INDEX IF NOT EXISTS idx_provision_relations_type ON provision_relations (relation_type);

CREATE TABLE IF NOT EXISTS date_rules (
    id UUID PRIMARY KEY,
    instrument_id UUID,
    provision_version_id UUID,
    source_document_id UUID NOT NULL,
    rule_type VARCHAR(50) NOT NULL,
    effective_date DATE,
    publication_date DATE,
    description TEXT NOT NULL,
    verification_status VARCHAR(50) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT fk_date_rules_instrument
        FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE CASCADE,
    CONSTRAINT fk_date_rules_provision_version
        FOREIGN KEY (provision_version_id) REFERENCES provision_versions (id) ON DELETE CASCADE,
    CONSTRAINT fk_date_rules_source_doc
        FOREIGN KEY (source_document_id) REFERENCES source_documents (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_date_rules_instrument ON date_rules (instrument_id);
CREATE INDEX IF NOT EXISTS idx_date_rules_prov_ver ON date_rules (provision_version_id);
CREATE INDEX IF NOT EXISTS idx_date_rules_type ON date_rules (rule_type);

CREATE TABLE IF NOT EXISTS corpus_releases (
    id UUID PRIMARY KEY,
    release_tag VARCHAR(100) NOT NULL UNIQUE,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    status VARCHAR(50) NOT NULL,
    published_at TIMESTAMPTZ,
    created_by VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_corpus_releases_status ON corpus_releases (status);

CREATE TABLE IF NOT EXISTS release_provisions (
    id UUID PRIMARY KEY,
    corpus_release_id UUID NOT NULL,
    provision_version_id UUID NOT NULL,
    included_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT uq_release_provisions_release_ver UNIQUE (corpus_release_id, provision_version_id),
    CONSTRAINT fk_release_provisions_release
        FOREIGN KEY (corpus_release_id) REFERENCES corpus_releases (id) ON DELETE RESTRICT,
    CONSTRAINT fk_release_provisions_prov_ver
        FOREIGN KEY (provision_version_id) REFERENCES provision_versions (id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_release_provisions_release ON release_provisions (corpus_release_id);
CREATE INDEX IF NOT EXISTS idx_release_provisions_prov_ver ON release_provisions (provision_version_id);
