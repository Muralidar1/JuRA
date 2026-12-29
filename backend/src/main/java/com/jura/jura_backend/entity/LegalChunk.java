package com.jura.jura_backend.entity;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(
    name = "legal_chunks",
    uniqueConstraints = {
        @UniqueConstraint(name = "uq_legal_chunks_chunk_id", columnNames = "chunk_id"),
        @UniqueConstraint(name = "uq_legal_chunks_qdrant_point_id", columnNames = "qdrant_point_id"),
        @UniqueConstraint(
            name = "uq_legal_chunks_release_ver_unit_idx",
            columnNames = {"corpus_release_id", "provision_version_id", "unit_type", "section_or_rule", "chunk_index"}
        )
    }
)
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class LegalChunk {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @Column(name = "chunk_id", nullable = false, length = 64)
    private String chunkId;

    @Column(name = "qdrant_point_id", nullable = false)
    private UUID qdrantPointId;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "instrument_id", nullable = false)
    private Instrument instrument;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "provision_id", nullable = false)
    private Provision provision;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "provision_version_id", nullable = false)
    private ProvisionVersion provisionVersion;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "source_document_id", nullable = false)
    private SourceDocument sourceDocument;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "corpus_release_id", nullable = false)
    private CorpusRelease corpusRelease;

    @Enumerated(EnumType.STRING)
    @Column(name = "unit_type", nullable = false, length = 30)
    private LegalUnitType unitType;

    @Column(name = "chapter", length = 255)
    private String chapter;

    @Column(name = "section_or_rule", length = 150)
    private String sectionOrRule;

    @Column(name = "heading", length = 500)
    private String heading;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "subsections", nullable = false, columnDefinition = "jsonb")
    @Builder.Default
    private JsonNode subsections = JsonNodeFactory.instance.arrayNode();

    @Column(name = "page_start", nullable = false)
    private Integer pageStart;

    @Column(name = "page_end", nullable = false)
    private Integer pageEnd;

    @Column(name = "chunk_index", nullable = false)
    private Integer chunkIndex;

    @Column(name = "total_chunks_in_unit", nullable = false)
    private Integer totalChunksInUnit;

    @Column(name = "chunk_text", nullable = false, columnDefinition = "TEXT")
    private String chunkText;

    @Column(name = "parsed_confidently", nullable = false)
    @Builder.Default
    private Boolean parsedConfidently = Boolean.TRUE;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    @PrePersist
    void onCreate() {
        validateInvariants();
        Instant now = Instant.now();
        if (id == null) {
            id = UUID.randomUUID();
        }
        if (subsections == null) {
            subsections = JsonNodeFactory.instance.arrayNode();
        }
        if (parsedConfidently == null) {
            parsedConfidently = Boolean.TRUE;
        }
        if (createdAt == null) {
            createdAt = now;
        }
        updatedAt = now;
    }

    @PreUpdate
    void onUpdate() {
        validateInvariants();
        updatedAt = Instant.now();
    }

    private void validateInvariants() {
        if (chunkId == null || chunkId.isBlank()) {
            throw new IllegalArgumentException("chunkId must not be blank");
        }
        if (qdrantPointId == null) {
            throw new IllegalArgumentException("qdrantPointId must not be null");
        }
        if (chunkText == null || chunkText.isBlank()) {
            throw new IllegalArgumentException("chunkText must not be blank");
        }
        if (pageStart == null || pageEnd == null || pageStart < 1 || pageEnd < pageStart) {
            throw new IllegalArgumentException("Invalid page range: pageStart=" + pageStart + ", pageEnd=" + pageEnd);
        }
        if (chunkIndex == null || totalChunksInUnit == null
                || chunkIndex < 0 || totalChunksInUnit < 1 || chunkIndex >= totalChunksInUnit) {
            throw new IllegalArgumentException(
                    "Invalid chunk index bounds: chunkIndex=" + chunkIndex + ", totalChunksInUnit=" + totalChunksInUnit);
        }
    }
}
