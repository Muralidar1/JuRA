package com.jura.jura_backend.entity;

import com.fasterxml.jackson.databind.JsonNode;
import com.jura.jura_backend.entity.enums.QueryStatus;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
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
@Table(name = "legal_queries")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class LegalQuery {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "user_email", referencedColumnName = "email", nullable = false)
    private User user;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "corpus_release_id", nullable = false)
    private CorpusRelease corpusRelease;

    @Column(name = "correlation_id", nullable = false, length = 64)
    private String correlationId;

    @Column(name = "original_query", nullable = false, columnDefinition = "TEXT")
    private String originalQuery;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 32)
    private QueryStatus status;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "final_response", columnDefinition = "jsonb")
    private JsonNode finalResponse;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "temporal_audit_trace", columnDefinition = "jsonb")
    private JsonNode temporalAuditTrace;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "retrieval_trace", columnDefinition = "jsonb")
    private JsonNode retrievalTrace;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "validation_summary", columnDefinition = "jsonb")
    private JsonNode validationSummary;

    @Column(name = "validated_at")
    private Instant validatedAt;

    @Column(name = "error_code", length = 64)
    private String errorCode;

    @Column(name = "error_message", columnDefinition = "TEXT")
    private String errorMessage;

    @Column(name = "created_at", nullable = false)
    @Builder.Default
    private Instant createdAt = Instant.now();

    @Column(name = "processing_started_at")
    private Instant processingStartedAt;

    @Column(name = "completed_at")
    private Instant completedAt;

    @Column(name = "updated_at", nullable = false)
    @Builder.Default
    private Instant updatedAt = Instant.now();
}
