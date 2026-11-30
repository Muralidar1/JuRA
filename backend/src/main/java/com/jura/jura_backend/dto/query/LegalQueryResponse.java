package com.jura.jura_backend.dto.query;

import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.temporal.TemporalAuditTrace;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class LegalQueryResponse {

    private UUID queryId;
    private String userEmail;
    private UUID corpusReleaseId;
    private String correlationId;
    private String originalQuery;
    private QueryStatus status;
    private RagResponseDto response;
    private TemporalAuditTrace temporalAuditTrace;
    private Map<String, Object> retrievalTrace;
    private String errorCode;
    private String errorMessage;
    private Instant createdAt;
    private Instant processingStartedAt;
    private Instant completedAt;
    private Instant updatedAt;
}
