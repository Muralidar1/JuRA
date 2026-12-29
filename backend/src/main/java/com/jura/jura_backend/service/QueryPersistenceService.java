package com.jura.jura_backend.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.dto.query.LegalQueryResponse;
import com.jura.jura_backend.dto.query.SubmitQueryRequest;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.LegalQuery;
import com.jura.jura_backend.entity.ReleaseProvision;
import com.jura.jura_backend.entity.User;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.exception.ForbiddenOperationException;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.exception.PythonServiceException;
import com.jura.jura_backend.exception.ResourceNotFoundException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.LegalQueryRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import com.jura.jura_backend.repository.UserRepository;
import com.jura.jura_backend.temporal.TemporalAuditTrace;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

@Slf4j
@Service
@RequiredArgsConstructor
public class QueryPersistenceService {

    private final LegalQueryRepository legalQueryRepository;
    private final UserRepository userRepository;
    private final CorpusReleaseRepository corpusReleaseRepository;
    private final ReleaseProvisionRepository releaseProvisionRepository;
    private final GroundingValidationService groundingValidationService;
    private final ObjectMapper objectMapper;

    public record PendingQueryContext(
            UUID queryId,
            String correlationId,
            String cleanedQuery,
            UUID corpusReleaseId,
            List<UUID> eligibleProvisionVersionIds
    ) {}

    @Transactional
    public PendingQueryContext createPendingQuery(String userEmail, SubmitQueryRequest request) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new ResourceNotFoundException("User not found with email: " + userEmail));

        CorpusRelease release = resolvePublishedRelease(request.getCorpusReleaseId());
        List<UUID> eligibleVersionIds = releaseProvisionRepository.findByCorpusReleaseId(release.getId())
                .stream()
                .map(rp -> rp.getProvisionVersion().getId())
                .distinct()
                .collect(Collectors.toList());

        UUID queryId = UUID.randomUUID();
        String correlationId = UUID.randomUUID().toString();
        String cleanedQuery = request.getQuery().trim();
        Instant now = Instant.now();

        LegalQuery entity = LegalQuery.builder()
                .id(queryId)
                .user(user)
                .corpusRelease(release)
                .correlationId(correlationId)
                .originalQuery(cleanedQuery)
                .status(QueryStatus.PENDING)
                .createdAt(now)
                .updatedAt(now)
                .build();

        legalQueryRepository.save(entity);
        log.info("Persisted PENDING queryId={} correlationId={} user={} releaseId={} eligibleVersions={}",
                queryId, correlationId, userEmail, release.getId(), eligibleVersionIds.size());

        return new PendingQueryContext(queryId, correlationId, cleanedQuery, release.getId(), eligibleVersionIds);
    }

    @Transactional
    public void markProcessing(UUID queryId) {
        LegalQuery entity = legalQueryRepository.findById(queryId)
                .orElseThrow(() -> new ResourceNotFoundException("Query not found: " + queryId));
        if (entity.getStatus() != QueryStatus.PENDING) {
            throw new IllegalStateException(
                    "Cannot transition query " + queryId + " to PROCESSING from status " + entity.getStatus()
            );
        }
        Instant now = Instant.now();
        entity.setStatus(QueryStatus.PROCESSING);
        entity.setProcessingStartedAt(now);
        entity.setUpdatedAt(now);
        legalQueryRepository.save(entity);
    }

    @Transactional
    public void saveTemporalAuditTrace(UUID queryId, TemporalAuditTrace trace) {
        if (trace == null) {
            return;
        }
        LegalQuery entity = legalQueryRepository.findById(queryId)
                .orElseThrow(() -> new ResourceNotFoundException("Query not found: " + queryId));
        entity.setTemporalAuditTrace(objectMapper.valueToTree(trace));
        entity.setUpdatedAt(Instant.now());
        legalQueryRepository.save(entity);
    }

    @Transactional
    public LegalQueryResponse completeWithTemporalOutcome(
            UUID queryId,
            QueryStatus terminalStatus,
            String errorCode,
            String errorMessage,
            TemporalAuditTrace trace
    ) {
        LegalQuery entity = legalQueryRepository.findById(queryId)
                .orElseThrow(() -> new ResourceNotFoundException("Query not found: " + queryId));
        if (entity.getStatus() != QueryStatus.PROCESSING) {
            throw new IllegalStateException(
                    "Cannot complete query " + queryId + " from non-PROCESSING status " + entity.getStatus()
            );
        }
        Instant now = Instant.now();
        entity.setStatus(terminalStatus);
        entity.setTemporalAuditTrace(trace != null ? objectMapper.valueToTree(trace) : null);
        if (entity.getRetrievalTrace() == null) {
            entity.setRetrievalTrace(objectMapper.valueToTree(java.util.Map.of(
                    "retrieval_mode", "not_executed",
                    "reason", errorCode != null ? errorCode : terminalStatus.name()
            )));
        }
        entity.setErrorCode(errorCode);
        entity.setErrorMessage(errorMessage);
        entity.setCompletedAt(now);
        entity.setUpdatedAt(now);
        LegalQuery saved = legalQueryRepository.save(entity);
        return toResponse(saved, null);
    }

    @Transactional
    public LegalQueryResponse completeQuery(
            UUID queryId,
            UUID expectedReleaseId,
            List<UUID> eligibleVersionIds,
            RagResponseDto ragResponse
    ) {
        LegalQuery entity = legalQueryRepository.findById(queryId)
                .orElseThrow(() -> new ResourceNotFoundException("Query not found: " + queryId));
        if (entity.getStatus() != QueryStatus.PROCESSING) {
            throw new IllegalStateException(
                    "Cannot complete query " + queryId + " from non-PROCESSING status " + entity.getStatus()
            );
        }

        QueryStatus terminalStatus = groundingValidationService.validateAndEnrich(
                queryId, expectedReleaseId, eligibleVersionIds, ragResponse
        );
        Instant now = Instant.now();
        entity.setStatus(terminalStatus);
        entity.setFinalResponse(objectMapper.valueToTree(ragResponse));
        if (ragResponse.getValidationSummary() != null) {
            entity.setValidationSummary(objectMapper.valueToTree(ragResponse.getValidationSummary()));
            entity.setValidatedAt(now);
        }
        if (ragResponse.getRetrievalMetadata() != null && ragResponse.getRetrievalMetadata().getRetrievalTrace() != null) {
            entity.setRetrievalTrace(objectMapper.valueToTree(ragResponse.getRetrievalMetadata().getRetrievalTrace()));
        }
        entity.setErrorCode(ragResponse.getErrorCode());
        entity.setErrorMessage(ragResponse.getErrorMessage());
        entity.setCompletedAt(now);
        entity.setUpdatedAt(now);

        LegalQuery saved = legalQueryRepository.save(entity);
        return toResponse(saved, ragResponse);
    }

    @Transactional
    public LegalQueryResponse failQuery(UUID queryId, String errorCode, String errorMessage) {
        LegalQuery entity = legalQueryRepository.findById(queryId)
                .orElseThrow(() -> new ResourceNotFoundException("Query not found: " + queryId));
        if (entity.getStatus() != QueryStatus.PENDING && entity.getStatus() != QueryStatus.PROCESSING) {
            throw new IllegalStateException(
                    "Cannot fail query " + queryId + " from terminal status " + entity.getStatus()
            );
        }
        Instant now = Instant.now();
        entity.setStatus(QueryStatus.FAILED);
        if (entity.getRetrievalTrace() == null) {
            entity.setRetrievalTrace(objectMapper.valueToTree(java.util.Map.of(
                    "retrieval_mode", "failed",
                    "error_code", errorCode != null ? errorCode : "FAILED",
                    "error_message", errorMessage != null ? errorMessage : ""
            )));
        }
        entity.setErrorCode(errorCode);
        entity.setErrorMessage(errorMessage);
        entity.setCompletedAt(now);
        entity.setUpdatedAt(now);
        LegalQuery saved = legalQueryRepository.save(entity);
        return toResponse(saved, null);
    }

    @Transactional(readOnly = true)
    public LegalQueryResponse getQueryForUser(String userEmail, UUID queryId) {
        LegalQuery entity = legalQueryRepository.findById(queryId)
                .orElseThrow(() -> new ResourceNotFoundException("Query not found: " + queryId));
        if (!entity.getUser().getEmail().equalsIgnoreCase(userEmail)) {
            throw new ForbiddenOperationException("You do not have access to this query");
        }
        return toResponse(entity, deserializeResponse(entity.getFinalResponse()));
    }

    @Transactional(readOnly = true)
    public List<LegalQueryResponse> getQueriesForUser(String userEmail) {
        return legalQueryRepository.findAllByUserEmailOrderByCreatedAtDesc(userEmail)
                .stream()
                .map(q -> toResponse(q, deserializeResponse(q.getFinalResponse())))
                .collect(Collectors.toList());
    }

    private CorpusRelease resolvePublishedRelease(UUID requestedReleaseId) {
        if (requestedReleaseId != null) {
            CorpusRelease release = corpusReleaseRepository.findById(requestedReleaseId)
                    .orElseThrow(() -> new ResourceNotFoundException("Corpus release not found: " + requestedReleaseId));
            if (release.getStatus() != CorpusReleaseStatus.PUBLISHED) {
                throw new InvalidRequestException(
                        "Corpus release '" + release.getReleaseTag() + "' is not published (status: " + release.getStatus() + ")"
                );
            }
            return release;
        }
        return corpusReleaseRepository.findFirstByStatusOrderByPublishedAtDesc(CorpusReleaseStatus.PUBLISHED)
                .orElseThrow(() -> new InvalidRequestException("No published corpus release is available for RAG queries"));
    }

    private void validatePythonDecisionBoundaries(
            UUID expectedReleaseId,
            List<UUID> eligibleVersionIds,
            RagResponseDto ragResponse
    ) {
        if (eligibleVersionIds == null) {
            throw new PythonServiceException(
                    "Eligible provision version list is missing; refusing unrestricted validation",
                    HttpStatus.BAD_GATEWAY
            );
        }

        if (ragResponse.getRetrievalMetadata() != null
                && ragResponse.getRetrievalMetadata().getCorpusReleaseId() != null
                && !expectedReleaseId.toString().equals(ragResponse.getRetrievalMetadata().getCorpusReleaseId())) {
            throw new PythonServiceException(
                    "Python returned evidence from an unauthorized corpus release",
                    HttpStatus.BAD_GATEWAY
            );
        }

        List<RagEvidenceDto> evidence = ragResponse.getEvidence();
        if (evidence == null || evidence.isEmpty()) {
            return;
        }

        if (eligibleVersionIds.isEmpty()) {
            throw new PythonServiceException(
                    "Python returned evidence when zero provision versions were eligible",
                    HttpStatus.BAD_GATEWAY
            );
        }

        Set<String> allowed = eligibleVersionIds.stream().map(UUID::toString).collect(Collectors.toSet());
        for (RagEvidenceDto ev : evidence) {
            if (ev.getCorpusReleaseId() == null || !expectedReleaseId.toString().equals(ev.getCorpusReleaseId())) {
                throw new PythonServiceException(
                        "Python returned evidence from an unauthorized corpus release",
                        HttpStatus.BAD_GATEWAY
                );
            }
            if (ev.getProvisionVersionId() == null || !allowed.contains(ev.getProvisionVersionId())) {
                throw new PythonServiceException(
                        "Python returned evidence outside Java-approved provision versions",
                        HttpStatus.BAD_GATEWAY
                );
            }
        }
    }

    private QueryStatus mapPythonStatus(String rawStatus) {
        if (rawStatus == null) {
            return QueryStatus.FAILED;
        }
        return switch (rawStatus.trim().toUpperCase()) {
            case "ANSWERED" -> QueryStatus.ANSWERED;
            case "PARTIAL", "PARTIAL_EVIDENCE" -> QueryStatus.PARTIAL;
            case "NEEDS_FACTS" -> QueryStatus.NEEDS_FACTS;
            case "CONFLICT" -> QueryStatus.CONFLICT;
            case "INSUFFICIENT_EVIDENCE" -> QueryStatus.INSUFFICIENT_EVIDENCE;
            case "OUT_OF_SCOPE" -> QueryStatus.OUT_OF_SCOPE;
            case "ANSWER_WITHHELD" -> QueryStatus.ANSWER_WITHHELD;
            default -> QueryStatus.FAILED;
        };
    }

    private RagResponseDto deserializeResponse(JsonNode node) {
        if (node == null || node.isNull()) {
            return null;
        }
        try {
            if (node.isTextual()) {
                return objectMapper.readValue(node.asText(), RagResponseDto.class);
            }
            return objectMapper.treeToValue(node, RagResponseDto.class);
        } catch (JsonProcessingException ex) {
            log.warn("Failed to deserialize stored final_response JSON: {}", ex.getMessage());
            return null;
        }
    }

    private TemporalAuditTrace deserializeAuditTrace(JsonNode node) {
        if (node == null || node.isNull()) {
            return null;
        }
        try {
            if (node.isTextual()) {
                return objectMapper.readValue(node.asText(), TemporalAuditTrace.class);
            }
            return objectMapper.treeToValue(node, TemporalAuditTrace.class);
        } catch (JsonProcessingException ex) {
            log.warn("Failed to deserialize stored temporal_audit_trace JSON: {}", ex.getMessage());
            return null;
        }
    }

    private java.util.Map<String, Object> deserializeRetrievalTrace(JsonNode node) {
        if (node == null || node.isNull()) {
            return null;
        }
        try {
            if (node.isTextual()) {
                return objectMapper.readValue(node.asText(), new TypeReference<>() {});
            }
            return objectMapper.convertValue(node, new TypeReference<>() {});
        } catch (Exception ex) {
            log.warn("Failed to deserialize stored retrieval_trace JSON: {}", ex.getMessage());
            return null;
        }
    }

    private LegalQueryResponse toResponse(LegalQuery entity, RagResponseDto ragResponse) {
        return LegalQueryResponse.builder()
                .queryId(entity.getId())
                .userEmail(entity.getUser().getEmail())
                .corpusReleaseId(entity.getCorpusRelease().getId())
                .correlationId(entity.getCorrelationId())
                .originalQuery(entity.getOriginalQuery())
                .status(entity.getStatus())
                .answerStatus(entity.getStatus())
                .directAnswer(ragResponse != null ? ragResponse.getAnswerSummary() : null)
                .claims(ragResponse != null ? ragResponse.getClaims() : null)
                .citations(ragResponse != null ? ragResponse.getCitations() : null)
                .missingInformation(ragResponse != null && ragResponse.getUncertainty() != null
                        ? ragResponse.getUncertainty().getMissingInformation() : null)
                .conflicts(ragResponse != null && ragResponse.getUncertainty() != null
                        ? ragResponse.getUncertainty().getConflicts() : null)
                .uncertainties(ragResponse != null ? ragResponse.getUncertainty() : null)
                .validationSummary(ragResponse != null ? ragResponse.getValidationSummary() : null)
                .retrievalTraceReference(entity.getRetrievalTrace() != null ? entity.getId() : null)
                .validatedAt(entity.getValidatedAt())
                .disclaimer(ragResponse != null ? ragResponse.getDisclaimer() : null)
                .response(ragResponse)
                .temporalAuditTrace(deserializeAuditTrace(entity.getTemporalAuditTrace()))
                .retrievalTrace(deserializeRetrievalTrace(entity.getRetrievalTrace()))
                .errorCode(entity.getErrorCode())
                .errorMessage(entity.getErrorMessage())
                .createdAt(entity.getCreatedAt())
                .processingStartedAt(entity.getProcessingStartedAt())
                .completedAt(entity.getCompletedAt())
                .updatedAt(entity.getUpdatedAt())
                .build();
    }
}
