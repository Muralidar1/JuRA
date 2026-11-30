package com.jura.jura_backend.service;

import com.jura.jura_backend.client.PythonRagClient;
import com.jura.jura_backend.dto.query.LegalQueryResponse;
import com.jura.jura_backend.dto.query.SubmitQueryRequest;
import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.exception.PythonServiceException;
import com.jura.jura_backend.service.QueryPersistenceService.PendingQueryContext;
import com.jura.jura_backend.temporal.TemporalApplicabilityService;
import com.jura.jura_backend.temporal.TemporalApplicabilityService.TemporalAssessment;
import com.jura.jura_backend.temporal.TemporalOutcomeStatus;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * Orchestrates Phase 6 legal queries using short database transactions:
 * 1) Persist PENDING query (short TX)
 * 2) Mark PROCESSING (short TX)
 * 3) Call Python AI engine outside any database transaction
 * 4) Validate and persist terminal status/response (short TX)
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class QueryOrchestrationService {

    private final QueryPersistenceService queryPersistenceService;
    private final PythonRagClient pythonRagClient;
    private final TemporalApplicabilityService temporalApplicabilityService;

    public LegalQueryResponse submitQuery(String userEmail, SubmitQueryRequest request) {
        PendingQueryContext ctx = queryPersistenceService.createPendingQuery(userEmail, request);
        queryPersistenceService.markProcessing(ctx.queryId());

        TemporalAssessment temporalAssessment = temporalApplicabilityService.evaluateForRelease(
                ctx.corpusReleaseId(),
                request
        );
        queryPersistenceService.saveTemporalAuditTrace(ctx.queryId(), temporalAssessment.auditTrace());

        TemporalOutcomeStatus outcome = temporalAssessment.evaluationResult().status();
        if (outcome == TemporalOutcomeStatus.NEEDS_FACTS) {
            String missing = String.join("; ", temporalAssessment.auditTrace().missingInformation());
            return queryPersistenceService.completeWithTemporalOutcome(
                    ctx.queryId(),
                    QueryStatus.NEEDS_FACTS,
                    "TEMPORAL_NEEDS_FACTS",
                    missing.isBlank() ? "Missing required temporal facts." : missing,
                    temporalAssessment.auditTrace()
            );
        }
        if (outcome == TemporalOutcomeStatus.CONFLICT) {
            return queryPersistenceService.completeWithTemporalOutcome(
                    ctx.queryId(),
                    QueryStatus.CONFLICT,
                    "TEMPORAL_CONFLICT",
                    "Conflicting approved temporal rules detected for candidate provisions.",
                    temporalAssessment.auditTrace()
            );
        }
        if (outcome == TemporalOutcomeStatus.UNCERTAIN) {
            boolean partial = !temporalAssessment.eligibleProvisionVersionIds().isEmpty();
            String errorCode = partial ? "TEMPORAL_PARTIAL_UNCERTAINTY" : "TEMPORAL_UNCERTAIN";
            String errorMsg = partial
                    ? "Partial temporal uncertainty detected; cannot return a definitive answer while candidate versions remain uncertain."
                    : "Temporal applicability cannot be confirmed due to unknown or unverified temporal metadata.";
            return queryPersistenceService.completeWithTemporalOutcome(
                    ctx.queryId(),
                    QueryStatus.TEMPORAL_UNCERTAIN,
                    errorCode,
                    errorMsg,
                    temporalAssessment.auditTrace()
            );
        }
        if (outcome == TemporalOutcomeStatus.NO_APPLICABLE_VERSION) {
            return queryPersistenceService.completeWithTemporalOutcome(
                    ctx.queryId(),
                    QueryStatus.TEMPORAL_NON_APPLICABLE,
                    "TEMPORAL_NO_APPLICABLE_VERSION",
                    "No provision versions in the corpus release are applicable for the evaluated temporal facts.",
                    temporalAssessment.auditTrace()
            );
        }

        List<UUID> effectiveEligibleIds = temporalAssessment.eligibleProvisionVersionIds();

        Map<String, Object> filters = buildFilters(request.getDocumentType(), request.getLegalStatus());
        RagQueryRequest ragRequest = RagQueryRequest.builder()
                .queryId(ctx.queryId())
                .query(ctx.cleanedQuery())
                .corpusReleaseId(ctx.corpusReleaseId())
                .eligibleProvisionVersionIds(effectiveEligibleIds)
                .topK(request.getTopK() != null ? request.getTopK() : 5)
                .minScore(request.getMinScore())
                .filters(filters)
                .build();

        try {
            RagResponseDto ragResponse = pythonRagClient.query(ragRequest, ctx.correlationId());
            return queryPersistenceService.completeQuery(
                    ctx.queryId(),
                    ctx.corpusReleaseId(),
                    effectiveEligibleIds,
                    ragResponse
            );
        } catch (PythonServiceException ex) {
            queryPersistenceService.failQuery(ctx.queryId(), "PYTHON_" + ex.getStatus().value(), ex.getMessage());
            throw ex;
        } catch (RuntimeException ex) {
            log.error("Unexpected orchestration failure for queryId={} correlationId={}: {}",
                    ctx.queryId(), ctx.correlationId(), ex.getMessage(), ex);
            queryPersistenceService.failQuery(ctx.queryId(), "ORCHESTRATION_ERROR", "Unexpected error during query execution");
            throw new PythonServiceException("Unexpected error during AI query orchestration", HttpStatus.INTERNAL_SERVER_ERROR);
        }
    }

    public LegalQueryResponse getQuery(String userEmail, UUID queryId) {
        return queryPersistenceService.getQueryForUser(userEmail, queryId);
    }

    public List<LegalQueryResponse> getUserQueries(String userEmail) {
        return queryPersistenceService.getQueriesForUser(userEmail);
    }

    private Map<String, Object> buildFilters(String documentType, String legalStatus) {
        Map<String, Object> filters = new LinkedHashMap<>();
        if (documentType != null && !documentType.isBlank()) {
            filters.put("document_type", documentType.trim());
        }
        if (legalStatus != null && !legalStatus.isBlank()) {
            filters.put("legal_status", legalStatus.trim());
        }
        return filters.isEmpty() ? null : filters;
    }
}
