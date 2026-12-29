package com.jura.jura_backend.client;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.exception.PythonServiceException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.HttpServerErrorException;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.net.SocketTimeoutException;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;

@Slf4j
@Component
public class PythonRagClient {

    private static final String CORRELATION_HEADER = "X-Correlation-ID";
    private static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";

    private final RestClient restClient;
    private final int maxRetries;
    private final long retryBackoffMs;
    private final String internalApiToken;

    @Autowired
    public PythonRagClient(
            @Value("${app.ai.python-base-url:http://localhost:8000}") String baseUrl,
            @Value("${app.ai.connect-timeout-ms:5000}") int connectTimeout,
            @Value("${app.ai.read-timeout-ms:60000}") int readTimeout,
            @Value("${app.ai.max-retries:0}") int maxRetries,
            @Value("${app.ai.retry-backoff-ms:150}") long retryBackoffMs,
            @Value("${app.internal.api-token:}") String internalApiToken
    ) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofMillis(connectTimeout));
        factory.setReadTimeout(Duration.ofMillis(readTimeout));

        this.restClient = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(factory)
                .build();
        this.maxRetries = Math.max(0, maxRetries);
        this.retryBackoffMs = Math.max(0L, retryBackoffMs);
        this.internalApiToken = internalApiToken != null ? internalApiToken.trim() : "";
    }

    PythonRagClient(RestClient restClient) {
        this(restClient, 0, 0L);
    }

    PythonRagClient(RestClient restClient, int maxRetries, long retryBackoffMs) {
        this.restClient = restClient;
        this.maxRetries = Math.max(0, maxRetries);
        this.retryBackoffMs = Math.max(0L, retryBackoffMs);
        this.internalApiToken = "";
    }

    public boolean isHealthy() {
        try {
            Map<?, ?> response = restClient.get()
                    .uri("/health")
                    .accept(MediaType.APPLICATION_JSON)
                    .retrieve()
                    .body(Map.class);
            return response != null && "ok".equalsIgnoreCase(String.valueOf(response.get("status")));
        } catch (Exception ex) {
            log.warn("Python AI Engine health check failed: {}", ex.getMessage());
            return false;
        }
    }

    public Map<String, Object> checkReadiness() {
        try {
            Map<?, ?> response = restClient.get()
                    .uri("/ready")
                    .accept(MediaType.APPLICATION_JSON)
                    .retrieve()
                    .body(Map.class);
            boolean ready = response != null && Boolean.TRUE.equals(response.get("ready"));
            Object deps = response != null ? response.get("dependencies") : null;
            return Map.of("ready", ready, "dependencies", deps != null ? deps : Map.of());
        } catch (Exception ex) {
            log.warn("Python AI Engine readiness check failed: {}", ex.getMessage());
            return Map.of("ready", false, "dependencies", Map.of());
        }
    }

    public RagResponseDto query(RagQueryRequest request) {
        return query(request, UUID.randomUUID().toString());
    }

    public RagResponseDto query(RagQueryRequest request, String correlationId) {
        if (request == null || request.getQuery() == null || request.getQuery().isBlank()) {
            throw new InvalidRequestException("Query must not be empty");
        }
        if (request.getCorpusReleaseId() == null) {
            throw new InvalidRequestException("corpus_release_id is mandatory for RAG queries");
        }
        String effectiveCorrelationId = (correlationId != null && !correlationId.isBlank())
                ? correlationId.trim()
                : UUID.randomUUID().toString();

        int totalAttempts = 1 + maxRetries;
        for (int attempt = 1; attempt <= totalAttempts; attempt++) {
            long startedNs = System.nanoTime();
            log.info(
                    "Sending Phase 6 RAG query correlationId={} queryId={} corpusReleaseId={} eligibleVersions={} topK={} attempt={}/{}",
                    effectiveCorrelationId,
                    request.getQueryId(),
                    request.getCorpusReleaseId(),
                    request.getEligibleProvisionVersionIds() != null ? request.getEligibleProvisionVersionIds().size() : null,
                    request.getTopK(),
                    attempt,
                    totalAttempts
            );

            try {
                var spec = restClient.post()
                        .uri("/rag/query")
                        .header(CORRELATION_HEADER, effectiveCorrelationId);
                if (!internalApiToken.isBlank()) {
                    spec = spec.header(INTERNAL_TOKEN_HEADER, internalApiToken);
                }
                RagResponseDto response = spec
                        .contentType(MediaType.APPLICATION_JSON)
                        .accept(MediaType.APPLICATION_JSON)
                        .body(request)
                        .retrieve()
                        .body(RagResponseDto.class);

                long elapsedMs = (System.nanoTime() - startedNs) / 1_000_000L;
                if (response == null || response.getStatus() == null || response.getStatus().isBlank()) {
                    log.error("Received malformed or empty status response correlationId={} elapsedMs={}", effectiveCorrelationId, elapsedMs);
                    throw new PythonServiceException("Malformed response received from AI engine", HttpStatus.BAD_GATEWAY);
                }

                if ("FAILED".equalsIgnoreCase(response.getStatus())) {
                    String summary = (response.getAnswerSummary() != null && !response.getAnswerSummary().isBlank())
                            ? response.getAnswerSummary()
                            : "AI engine failed to generate a grounded response";
                    log.warn("Python AI engine returned FAILED status correlationId={} errorCode={} elapsedMs={}",
                            effectiveCorrelationId, response.getErrorCode(), elapsedMs);
                    throw new PythonServiceException(summary, HttpStatus.BAD_GATEWAY);
                }

                if (response.getAnswerSummary() == null) {
                    log.error("Received null answer_summary correlationId={} status={}", effectiveCorrelationId, response.getStatus());
                    throw new PythonServiceException(
                            "Malformed response received from AI engine: missing answer_summary",
                            HttpStatus.BAD_GATEWAY
                    );
                }

                log.info("Received RAG response correlationId={} status={} claims={} evidence={} elapsedMs={}",
                        effectiveCorrelationId,
                        response.getStatus(),
                        response.getClaims() != null ? response.getClaims().size() : 0,
                        response.getEvidence() != null ? response.getEvidence().size() : 0,
                        elapsedMs);
                return response;
            } catch (HttpClientErrorException ex) {
                int code = ex.getStatusCode().value();
                log.warn("Python AI engine returned 4xx correlationId={} status={}", effectiveCorrelationId, code);
                if (code == HttpStatus.BAD_REQUEST.value()) {
                    throw new PythonServiceException("AI engine rejected request parameters", HttpStatus.BAD_REQUEST);
                }
                if (code == HttpStatus.UNPROCESSABLE_ENTITY.value()) {
                    throw new PythonServiceException("AI engine validation failed for request", HttpStatus.UNPROCESSABLE_ENTITY);
                }
                throw new PythonServiceException("AI engine rejected request with status " + code, HttpStatus.BAD_GATEWAY);
            } catch (HttpServerErrorException ex) {
                int code = ex.getStatusCode().value();
                log.error("Python AI engine returned 5xx correlationId={} status={} attempt={}", effectiveCorrelationId, code, attempt);
                if (code == HttpStatus.SERVICE_UNAVAILABLE.value()) {
                    if (attempt < totalAttempts) {
                        sleepBackoff();
                        continue;
                    }
                    throw new PythonServiceException("AI engine dependency is unavailable", HttpStatus.SERVICE_UNAVAILABLE);
                }
                if (code == HttpStatus.GATEWAY_TIMEOUT.value()) {
                    throw new PythonServiceException("AI engine upstream request timed out", HttpStatus.GATEWAY_TIMEOUT);
                }
                throw new PythonServiceException("AI engine internal error occurred", HttpStatus.BAD_GATEWAY);
            } catch (ResourceAccessException ex) {
                boolean isTimeout = hasCause(ex, SocketTimeoutException.class)
                        || (ex.getMessage() != null && ex.getMessage().toLowerCase().contains("timed out"));
                if (isTimeout) {
                    log.error("Timed out waiting for Python AI engine correlationId={}: {}", effectiveCorrelationId, ex.getMessage());
                    throw new PythonServiceException("Python AI engine request timed out", ex, HttpStatus.GATEWAY_TIMEOUT);
                }
                log.error("Failed to connect to Python AI engine correlationId={} attempt={}: {}", effectiveCorrelationId, attempt, ex.getMessage());
                if (attempt < totalAttempts) {
                    sleepBackoff();
                    continue;
                }
                throw new PythonServiceException("Python AI engine is unreachable", ex, HttpStatus.SERVICE_UNAVAILABLE);
            } catch (PythonServiceException ex) {
                throw ex;
            } catch (RestClientException ex) {
                if (hasCause(ex, SocketTimeoutException.class)) {
                    log.error("Timed out reading response from Python AI engine correlationId={}: {}", effectiveCorrelationId, ex.getMessage());
                    throw new PythonServiceException("Python AI engine request timed out", ex, HttpStatus.GATEWAY_TIMEOUT);
                }
                log.error("Failed to parse Python AI engine response correlationId={}: {}", effectiveCorrelationId, ex.getMessage());
                throw new PythonServiceException("Malformed response received from AI engine", ex, HttpStatus.BAD_GATEWAY);
            } catch (Exception ex) {
                log.error("Unexpected error communicating with Python AI engine correlationId={}: {}", effectiveCorrelationId, ex.getMessage(), ex);
                throw new PythonServiceException("Unexpected error during AI generation", HttpStatus.INTERNAL_SERVER_ERROR);
            }
        }
        throw new PythonServiceException("AI engine is unavailable", HttpStatus.SERVICE_UNAVAILABLE);
    }

    private void sleepBackoff() {
        if (retryBackoffMs <= 0L) {
            return;
        }
        try {
            Thread.sleep(retryBackoffMs);
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
        }
    }

    private boolean hasCause(Throwable throwable, Class<? extends Throwable> targetType) {
        Throwable current = throwable;
        while (current != null) {
            if (targetType.isInstance(current)) {
                return true;
            }
            current = current.getCause();
        }
        return false;
    }
}
