package com.jura.jura_backend.dto.query;

import com.jura.jura_backend.dto.rag.CitationDto;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.dto.rag.RagUncertaintyDto;
import com.jura.jura_backend.dto.rag.ValidationSummaryDto;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.temporal.TemporalAuditTrace;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.Instant;
import java.util.List;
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
    private QueryStatus answerStatus;
    private String directAnswer;
    private List<RagClaimDto> claims;
    private List<CitationDto> citations;
    private List<String> missingInformation;
    private List<Map<String, Object>> conflicts;
    private RagUncertaintyDto uncertainties;
    private ValidationSummaryDto validationSummary;
    private UUID retrievalTraceReference;
    private Instant validatedAt;
    private String disclaimer;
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
