package com.jura.jura_backend.client;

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

@Slf4j
@Component
public class PythonRagClient {

    private final RestClient restClient;

    @Autowired
    public PythonRagClient(
            @Value("${app.ai.python-base-url:http://localhost:8000}") String baseUrl,
            @Value("${app.ai.connect-timeout-ms:5000}") int connectTimeout,
            @Value("${app.ai.read-timeout-ms:60000}") int readTimeout
    ) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofMillis(connectTimeout));
        factory.setReadTimeout(Duration.ofMillis(readTimeout));

        this.restClient = RestClient.builder()
                .baseUrl(baseUrl)
                .requestFactory(factory)
                .build();
    }

    PythonRagClient(RestClient restClient) {
        this.restClient = restClient;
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

    public RagResponseDto query(RagQueryRequest request) {
        if (request == null || request.getQuery() == null || request.getQuery().isBlank()) {
            throw new InvalidRequestException("Query must not be empty");
        }
        if (request.getCorpusReleaseId() == null) {
            throw new InvalidRequestException("corpus_release_id is mandatory for RAG queries");
        }

        log.info("Sending Phase 5 RAG query to Python AI engine: corpusReleaseId={}, topK={}",
                request.getCorpusReleaseId(), request.getTopK());

        try {
            RagResponseDto response = restClient.post()
                    .uri("/rag/query")
                    .contentType(MediaType.APPLICATION_JSON)
                    .accept(MediaType.APPLICATION_JSON)
                    .body(request)
                    .retrieve()
                    .body(RagResponseDto.class);

            if (response == null || response.getStatus() == null || response.getStatus().isBlank()) {
                log.error("Received malformed or empty status response from Python AI engine");
                throw new PythonServiceException("Malformed response received from AI engine", HttpStatus.BAD_GATEWAY);
            }

            if ("FAILED".equalsIgnoreCase(response.getStatus())) {
                String summary = (response.getAnswerSummary() != null && !response.getAnswerSummary().isBlank())
                        ? response.getAnswerSummary()
                        : "AI engine failed to generate a grounded response";
                log.warn("Python AI engine returned FAILED status: {}", summary);
                throw new PythonServiceException(summary, HttpStatus.BAD_GATEWAY);
            }

            if (response.getAnswerSummary() == null) {
                log.error("Received null answer_summary from Python AI engine (status={})", response.getStatus());
                throw new PythonServiceException(
                        "Malformed response received from AI engine: missing answer_summary",
                        HttpStatus.BAD_GATEWAY
                );
            }

            log.info("Received Phase 5 RAG response: status={}, claims={}, evidence={}",
                    response.getStatus(),
                    response.getClaims() != null ? response.getClaims().size() : 0,
                    response.getEvidence() != null ? response.getEvidence().size() : 0);

            return response;
        } catch (HttpClientErrorException ex) {
            int code = ex.getStatusCode().value();
            log.warn("Python AI engine returned 4xx client error: {}", code);
            if (code == HttpStatus.BAD_REQUEST.value()) {
                throw new PythonServiceException("AI engine rejected request parameters", HttpStatus.BAD_REQUEST);
            }
            if (code == HttpStatus.UNPROCESSABLE_ENTITY.value()) {
                throw new PythonServiceException("AI engine validation failed for request", HttpStatus.UNPROCESSABLE_ENTITY);
            }
            throw new PythonServiceException("AI engine rejected request with status " + code, HttpStatus.BAD_GATEWAY);
        } catch (HttpServerErrorException ex) {
            int code = ex.getStatusCode().value();
            log.error("Python AI engine returned 5xx server error: {}", code);
            if (code == HttpStatus.SERVICE_UNAVAILABLE.value()) {
                throw new PythonServiceException("AI engine dependency is unavailable", HttpStatus.SERVICE_UNAVAILABLE);
            }
            if (code == HttpStatus.GATEWAY_TIMEOUT.value()) {
                throw new PythonServiceException("AI engine upstream request timed out", HttpStatus.GATEWAY_TIMEOUT);
            }
            throw new PythonServiceException("AI engine internal error occurred", HttpStatus.BAD_GATEWAY);
        } catch (ResourceAccessException ex) {
            if (hasCause(ex, SocketTimeoutException.class)
                    || (ex.getMessage() != null && ex.getMessage().toLowerCase().contains("timed out"))) {
                log.error("Timed out waiting for Python AI engine: {}", ex.getMessage());
                throw new PythonServiceException("Python AI engine request timed out", ex, HttpStatus.GATEWAY_TIMEOUT);
            }
            log.error("Failed to connect to Python AI engine: {}", ex.getMessage());
            throw new PythonServiceException("Python AI engine is unreachable", ex, HttpStatus.SERVICE_UNAVAILABLE);
        } catch (PythonServiceException ex) {
            throw ex;
        } catch (RestClientException ex) {
            if (hasCause(ex, SocketTimeoutException.class)) {
                log.error("Timed out reading response from Python AI engine: {}", ex.getMessage());
                throw new PythonServiceException("Python AI engine request timed out", ex, HttpStatus.GATEWAY_TIMEOUT);
            }
            log.error("Failed to parse Python AI engine response: {}", ex.getMessage());
            throw new PythonServiceException("Malformed response received from AI engine", ex, HttpStatus.BAD_GATEWAY);
        } catch (Exception ex) {
            log.error("Unexpected error communicating with Python AI engine: {}", ex.getMessage(), ex);
            throw new PythonServiceException("Unexpected error during AI generation", HttpStatus.INTERNAL_SERVER_ERROR);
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
