package com.jura.jura_backend.client;

import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.exception.PythonServiceException;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;

import java.io.IOException;
import java.net.SocketTimeoutException;
import java.util.Map;
import java.util.UUID;

import static org.hamcrest.Matchers.containsString;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.*;
import static org.springframework.test.web.client.response.MockRestResponseCreators.*;

class PythonRagClientTest {

    private MockRestServiceServer mockServer;
    private PythonRagClient client;
    private UUID releaseId;

    @BeforeEach
    void setUp() {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://localhost:8000");
        mockServer = MockRestServiceServer.bindTo(builder).build();
        client = new PythonRagClient(builder.build());
        releaseId = UUID.fromString("11111111-1111-1111-1111-111111111111");
    }

    @Test
    void shouldCallRagQueryEndpointWithCorpusReleaseIdAndDeserializeStructuredClaims() {
        String responseJson = """
                {
                  "query": "What is Section 10?",
                  "status": "ANSWERED",
                  "answer_summary": "Section 10 governs pecuniary jurisdiction.",
                  "disclaimer": "Legal research summary only.",
                  "claims": [
                    {
                      "statement": "Tribunal hears disputes up to fifty lakh rupees.",
                      "evidence_ids": ["chunk-1"],
                      "unverified_evidence_ids": []
                    }
                  ],
                  "uncertainty": {
                    "insufficient_evidence": false,
                    "missing_information": [],
                    "rejected_evidence_ids": [],
                    "notes": []
                  },
                  "retrieval_metadata": {
                    "top_k": 5,
                    "min_score": 0.25,
                    "retrieved_count": 1,
                    "filtered_count": 1,
                    "context_chunk_ids": ["chunk-1"],
                    "excluded_for_budget_ids": [],
                    "unhydrated_chunk_ids": [],
                    "estimated_context_tokens": 42,
                    "context_overflow": false,
                    "provider": "gemini",
                    "model_name": "gemini-2.0-flash",
                    "corpus_release_id": "11111111-1111-1111-1111-111111111111"
                  },
                  "evidence": [
                    {
                      "chunk_id": "chunk-1",
                      "point_id": "pt-1",
                      "score": 0.91,
                      "instrument_id": "inst-1",
                      "provision_id": "prov-1",
                      "provision_version_id": "ver-1",
                      "document_id": "doc-1",
                      "corpus_release_id": "11111111-1111-1111-1111-111111111111",
                      "section_number": "Section 10",
                      "heading": "Jurisdiction",
                      "page_start": 3,
                      "page_end": 3,
                      "legal_status": "IN_FORCE",
                      "text": "Section 10 text",
                      "text_resolved": true
                    }
                  ]
                }
                """;

        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().contentType(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.query").value("What is Section 10?"))
                .andExpect(jsonPath("$.corpus_release_id").value(releaseId.toString()))
                .andExpect(jsonPath("$.top_k").value(5))
                .andExpect(jsonPath("$.filters.legal_status").value("IN_FORCE"))
                .andRespond(withSuccess(responseJson, MediaType.APPLICATION_JSON));

        RagQueryRequest req = RagQueryRequest.builder()
                .query("What is Section 10?")
                .corpusReleaseId(releaseId)
                .topK(5)
                .filters(Map.of("legal_status", "IN_FORCE"))
                .build();

        RagResponseDto res = client.query(req);

        assertEquals("ANSWERED", res.getStatus());
        assertEquals("Section 10 governs pecuniary jurisdiction.", res.getAnswerSummary());
        assertEquals("Legal research summary only.", res.getDisclaimer());
        assertEquals(1, res.getClaims().size());
        assertEquals("chunk-1", res.getClaims().get(0).getEvidenceIds().get(0));
        assertEquals(1, res.getEvidence().size());
        assertEquals("Section 10", res.getEvidence().get(0).getSectionNumber());
        assertNotNull(res.getRetrievalMetadata());
        assertEquals("gemini", res.getRetrievalMetadata().getProvider());
        mockServer.verify();
    }

    @Test
    void shouldReturnInsufficientAndPartialEvidenceResponsesWithoutThrowing() {
        String partialJson = """
                {
                  "query": "Test partial",
                  "status": "PARTIAL_EVIDENCE",
                  "answer_summary": "Partial answer.",
                  "disclaimer": "Disclaimer",
                  "claims": [],
                  "uncertainty": {
                    "insufficient_evidence": true,
                    "missing_information": ["Missing rules"],
                    "rejected_evidence_ids": ["hallucinated-1"],
                    "notes": ["Partial hydration"]
                  },
                  "retrieval_metadata": {"top_k": 5, "min_score": 0.25},
                  "evidence": []
                }
                """;

        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withSuccess(partialJson, MediaType.APPLICATION_JSON));

        RagResponseDto partial = client.query(RagQueryRequest.builder()
                .query("Test partial")
                .corpusReleaseId(releaseId)
                .build());

        assertEquals("PARTIAL_EVIDENCE", partial.getStatus());
        assertTrue(partial.getUncertainty().isInsufficientEvidence());
        assertEquals("hallucinated-1", partial.getUncertainty().getRejectedEvidenceIds().get(0));
        mockServer.verify();
    }

    @Test
    void shouldMapPythonHttpErrorsAppropriately() {
        RagQueryRequest req = RagQueryRequest.builder()
                .query("Test")
                .corpusReleaseId(releaseId)
                .build();

        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withStatus(HttpStatus.BAD_REQUEST).body("{\"error_code\":\"INVALID_QUERY\"}"));
        PythonServiceException ex400 = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.BAD_REQUEST, ex400.getStatus());

        mockServer.reset();
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withStatus(HttpStatus.UNPROCESSABLE_ENTITY).body("{\"error_code\":\"VALIDATION_ERROR\"}"));
        PythonServiceException ex422 = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.UNPROCESSABLE_ENTITY, ex422.getStatus());

        mockServer.reset();
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE).body("{\"error_code\":\"DEPENDENCY_UNAVAILABLE\"}"));
        PythonServiceException ex503 = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.SERVICE_UNAVAILABLE, ex503.getStatus());
    }

    @Test
    void shouldThrowBadGatewayOnPythonFailedStatusOrMalformedBody() {
        RagQueryRequest req = RagQueryRequest.builder()
                .query("Test")
                .corpusReleaseId(releaseId)
                .build();

        String failedJson = """
                {
                  "query": "Test",
                  "status": "FAILED",
                  "answer_summary": "RAG generation failed (LLM_TIMEOUT): timeout",
                  "claims": [],
                  "retrieval_metadata": {"top_k": 5, "min_score": 0.25},
                  "evidence": []
                }
                """;
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withSuccess(failedJson, MediaType.APPLICATION_JSON));
        PythonServiceException failedEx = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.BAD_GATEWAY, failedEx.getStatus());
        assertTrue(failedEx.getMessage().contains("LLM_TIMEOUT"));

        mockServer.reset();
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withSuccess("not-valid-json{{{", MediaType.APPLICATION_JSON));
        PythonServiceException malformedEx = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.BAD_GATEWAY, malformedEx.getStatus());
    }

    @Test
    void shouldDistinguishConnectionFailureAndTimeout() {
        RagQueryRequest req = RagQueryRequest.builder()
                .query("Test")
                .corpusReleaseId(releaseId)
                .build();

        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(request -> {
                    throw new ResourceAccessException("Connection refused", new IOException("Connection refused"));
                });
        PythonServiceException connEx = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.SERVICE_UNAVAILABLE, connEx.getStatus());

        mockServer.reset();
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(request -> {
                    throw new ResourceAccessException("Read timed out", new SocketTimeoutException("Read timed out"));
                });
        PythonServiceException timeoutEx = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.GATEWAY_TIMEOUT, timeoutEx.getStatus());

        mockServer.reset();
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(request -> {
                    throw new org.springframework.web.client.RestClientException(
                            "Error while extracting response", new SocketTimeoutException("Read timed out"));
                });
        PythonServiceException wrappedTimeoutEx = assertThrows(PythonServiceException.class, () -> client.query(req));
        assertEquals(HttpStatus.GATEWAY_TIMEOUT, wrappedTimeoutEx.getStatus());
    }

    @Test
    void shouldRejectMissingCorpusReleaseIdBeforeCallingPython() {
        RagQueryRequest req = RagQueryRequest.builder().query("Test").build();
        assertThrows(InvalidRequestException.class, () -> client.query(req));
        mockServer.verify();
    }

    @Test
    void shouldSendCorrelationIdAndRetryTransient503OnceWithoutRetrying400() {
        RestClient.Builder retryBuilder = RestClient.builder().baseUrl("http://localhost:8000");
        MockRestServiceServer retryServer = MockRestServiceServer.bindTo(retryBuilder).build();
        PythonRagClient retryClient = new PythonRagClient(retryBuilder.build(), 1, 0L);

        UUID queryId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        RagQueryRequest req = RagQueryRequest.builder()
                .queryId(queryId)
                .query("Retry test")
                .corpusReleaseId(releaseId)
                .eligibleProvisionVersionIds(java.util.List.of(verId))
                .build();

        String okJson = """
                {
                  "query_id": "%s",
                  "query": "Retry test",
                  "status": "ANSWERED",
                  "answer_summary": "Recovered on retry.",
                  "claims": [],
                  "retrieval_metadata": {"top_k": 5, "min_score": 0.25},
                  "evidence": []
                }
                """.formatted(queryId);

        retryServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andExpect(header("X-Correlation-ID", "corr-retry-1"))
                .andExpect(jsonPath("$.query_id").value(queryId.toString()))
                .andExpect(jsonPath("$.eligible_provision_version_ids[0]").value(verId.toString()))
                .andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE));

        retryServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andExpect(header("X-Correlation-ID", "corr-retry-1"))
                .andRespond(withSuccess(okJson, MediaType.APPLICATION_JSON));

        RagResponseDto res = retryClient.query(req, "corr-retry-1");
        assertEquals("ANSWERED", res.getStatus());
        assertEquals(queryId, res.getQueryId());
        retryServer.verify();

        // 400 Bad Request must NOT be retried
        retryServer.reset();
        retryServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andRespond(withStatus(HttpStatus.BAD_REQUEST));
        assertThrows(PythonServiceException.class, () -> retryClient.query(req, "corr-no-retry"));
        retryServer.verify();

        // Default client (maxRetries=0) must make only 1 attempt on 503 to prevent duplicate LLM execution
        mockServer.reset();
        mockServer.expect(requestTo("http://localhost:8000/rag/query"))
                .andExpect(header("X-Correlation-ID", "corr-single-attempt"))
                .andExpect(jsonPath("$.query_id").value(queryId.toString()))
                .andRespond(withStatus(HttpStatus.SERVICE_UNAVAILABLE));
        PythonServiceException ex503 = assertThrows(
                PythonServiceException.class,
                () -> client.query(req, "corr-single-attempt")
        );
        assertEquals(HttpStatus.SERVICE_UNAVAILABLE, ex503.getStatus());
        mockServer.verify();
    }
}
