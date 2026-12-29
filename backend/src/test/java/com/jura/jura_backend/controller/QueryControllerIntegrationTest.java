package com.jura.jura_backend.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.client.PythonRagClient;
import com.jura.jura_backend.dto.corpus.CreateCorpusReleaseRequest;
import com.jura.jura_backend.dto.query.SubmitQueryRequest;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.dto.rag.RagRetrievalMetadataDto;
import com.jura.jura_backend.dto.rag.RagUncertaintyDto;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.LegalQuery;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.ReleaseProvision;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.User;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DocumentType;
import com.jura.jura_backend.entity.enums.InstrumentType;
import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.entity.enums.VersionStatus;
import com.jura.jura_backend.exception.PythonServiceException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.InstrumentRepository;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.LegalQueryRepository;
import com.jura.jura_backend.repository.ProvisionRepository;
import com.jura.jura_backend.repository.ProvisionVersionRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import com.jura.jura_backend.repository.SourceDocumentRepository;
import com.jura.jura_backend.repository.UserRepository;
import com.jura.jura_backend.security.JwtService;
import com.jura.jura_backend.service.CorpusReleaseService;
import com.jura.jura_backend.temporal.TemporalRuleEngine;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class QueryControllerIntegrationTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private JwtService jwtService;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private InstrumentRepository instrumentRepository;

    @Autowired
    private SourceDocumentRepository sourceDocumentRepository;

    @Autowired
    private ProvisionRepository provisionRepository;

    @Autowired
    private ProvisionVersionRepository provisionVersionRepository;

    @Autowired
    private CorpusReleaseRepository corpusReleaseRepository;

    @Autowired
    private ReleaseProvisionRepository releaseProvisionRepository;

    @Autowired
    private LegalQueryRepository legalQueryRepository;

    @Autowired
    private LegalChunkRepository legalChunkRepository;

    @Autowired
    private CorpusReleaseService corpusReleaseService;

    @MockitoBean
    private PythonRagClient pythonRagClient;

    private String tokenA;
    private String tokenB;
    private UUID releaseId;
    private UUID eligibleVersionId;

    @BeforeEach
    void setUp() {
        legalQueryRepository.deleteAll();
        legalChunkRepository.deleteAll();

        String emailA = "p6usera@jura.law";
        String emailB = "p6userb@jura.law";
        if (userRepository.findByEmail(emailA).isEmpty()) {
            userRepository.save(User.builder().email(emailA).name("User A").passwordHash("hash").role("USER").build());
        }
        if (userRepository.findByEmail(emailB).isEmpty()) {
            userRepository.save(User.builder().email(emailB).name("User B").passwordHash("hash").role("USER").build());
        }

        tokenA = jwtService.generateToken(new org.springframework.security.core.userdetails.User(
                emailA, "hash", List.of(new SimpleGrantedAuthority("ROLE_USER"))));
        tokenB = jwtService.generateToken(new org.springframework.security.core.userdetails.User(
                emailB, "hash", List.of(new SimpleGrantedAuthority("ROLE_USER"))));

        Instrument inst = instrumentRepository.save(Instrument.builder()
                .id(UUID.randomUUID())
                .code("P6_ACT_" + UUID.randomUUID().toString().substring(0, 6))
                .title("Phase 6 Test Act")
                .shortTitle("P6 Act")
                .instrumentType(InstrumentType.ACT)
                .jurisdiction("India")
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        SourceDocument doc = sourceDocumentRepository.save(SourceDocument.builder()
                .id(UUID.randomUUID())
                .sourceCode("P6-DOC-" + UUID.randomUUID().toString().substring(0, 6))
                .instrument(inst)
                .documentTitle("P6 Source PDF")
                .documentType(DocumentType.STATUTE_PDF)
                .versionStatus(VersionStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        Provision prov = provisionRepository.save(Provision.builder()
                .id(UUID.randomUUID())
                .instrument(inst)
                .provisionCode("SEC_34_" + UUID.randomUUID().toString().substring(0, 6))
                .provisionLabel("Section 34")
                .heading("Jurisdiction")
                .build());

        ProvisionVersion version = provisionVersionRepository.save(ProvisionVersion.builder()
                .id(UUID.randomUUID())
                .provision(prov)
                .instrument(inst)
                .sourceDocument(doc)
                .versionNumber(1)
                .contentText("Section 34 text")
                .validFrom(LocalDate.of(2020, 7, 20))
                .isOpenEnded(true)
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());
        eligibleVersionId = version.getId();

        var draft = corpusReleaseService.createDraftRelease(
                CreateCorpusReleaseRequest.builder()
                        .releaseTag("p6-rel-" + UUID.randomUUID().toString().substring(0, 6))
                        .title("Phase 6 Published Release")
                        .provisionVersionIds(List.of(eligibleVersionId))
                        .build(),
                emailA
        );
        releaseId = corpusReleaseService.publishRelease(draft.getId()).getId();
        CorpusRelease publishedRel = corpusReleaseRepository.findById(releaseId).orElseThrow();
        int idx = 0;
        for (String cid : List.of("chunk-1", "c1", "c_rel", "chunk-p", "chunk-unretrieved")) {
            legalChunkRepository.save(LegalChunk.builder()
                    .id(UUID.randomUUID())
                    .chunkId(cid)
                    .qdrantPointId(UUID.randomUUID())
                    .corpusRelease(publishedRel)
                    .instrument(inst)
                    .provision(prov)
                    .provisionVersion(version)
                    .sourceDocument(doc)
                    .unitType(LegalUnitType.SECTION)
                    .sectionOrRule("34")
                    .heading("Jurisdiction")
                    .pageStart(1)
                    .pageEnd(1)
                    .chunkIndex(idx++)
                    .totalChunksInUnit(5)
                    .chunkText("District Commission hears claims up to 50 lakh.")
                    .build());
        }
    }

    @Test
    void shouldExecuteSuccessfulQueryLifecycleAndEnforceOwnership() throws Exception {
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString())).thenAnswer(inv -> {
            RagQueryRequest req = inv.getArgument(0);
            assertNotNull(req.getQueryId());
            assertEquals(releaseId, req.getCorpusReleaseId());
            assertEquals(List.of(eligibleVersionId), req.getEligibleProvisionVersionIds());
            return RagResponseDto.builder()
                    .queryId(req.getQueryId())
                    .query(req.getQuery())
                    .status("ANSWERED")
                    .answerSummary("District Commission hears claims up to 50 lakh.")
                    .disclaimer("Research summary only.")
                    .claims(List.of(RagClaimDto.builder().statement("Claim 1").evidenceIds(List.of("chunk-1")).build()))
                    .uncertainty(RagUncertaintyDto.builder().insufficientEvidence(false).build())
                    .retrievalMetadata(RagRetrievalMetadataDto.builder()
                            .topK(5)
                            .minScore(0.25)
                            .corpusReleaseId(releaseId.toString())
                            .retrievalMode("hybrid")
                            .retrievalTrace(Map.of("retrieval_mode", "hybrid", "rrf_k", 60))
                            .build())
                    .evidence(List.of(RagEvidenceDto.builder()
                            .chunkId("chunk-1")
                            .pointId("pt-1")
                            .score(0.95)
                            .provisionVersionId(eligibleVersionId.toString())
                            .corpusReleaseId(releaseId.toString())
                            .text("Section 34 text")
                            .textResolved(true)
                            .build()))
                    .build();
        });

        SubmitQueryRequest req = SubmitQueryRequest.builder()
                .query("What is the jurisdiction under Section 34?")
                .dateFacts(Map.of(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2024, 1, 1)))
                .build();

        MvcResult res = mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(req)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("ANSWERED"))
                .andExpect(jsonPath("$.corpusReleaseId").value(releaseId.toString()))
                .andExpect(jsonPath("$.response.claims[0].evidence_ids[0]").value("chunk-1"))
                .andExpect(jsonPath("$.temporalAuditTrace.warnings[0]").value(TemporalRuleEngine.USER_PROVIDED_DATE_WARNING))
                .andExpect(jsonPath("$.temporalAuditTrace.dateFactsConsidered[0].independentlyVerified").value(false))
                .andReturn();

        UUID queryId = UUID.fromString(objectMapper.readTree(res.getResponse().getContentAsString()).get("queryId").asText());
        LegalQuery stored = legalQueryRepository.findById(queryId).orElseThrow();
        assertEquals(QueryStatus.ANSWERED, stored.getStatus());
        assertNotNull(stored.getProcessingStartedAt());
        assertNotNull(stored.getCompletedAt());
        assertNotNull(stored.getFinalResponse());
        assertNotNull(stored.getTemporalAuditTrace());
        assertTrue(stored.getTemporalAuditTrace().toString().contains(TemporalRuleEngine.USER_PROVIDED_DATE_WARNING));

        // Owner can fetch query (and retrieve persisted temporal warning & retrieval trace); other user receives 403
        mockMvc.perform(get("/api/queries/" + queryId).header("Authorization", "Bearer " + tokenA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.queryId").value(queryId.toString()))
                .andExpect(jsonPath("$.temporalAuditTrace.warnings[0]").value(TemporalRuleEngine.USER_PROVIDED_DATE_WARNING))
                .andExpect(jsonPath("$.retrievalTrace.retrieval_mode").value("hybrid"));

        mockMvc.perform(get("/api/queries/" + queryId).header("Authorization", "Bearer " + tokenB))
                .andExpect(status().isForbidden());
    }

    @Test
    void shouldPersistEmptyEvidenceAndPythonFailureStatusesCleanly() throws Exception {
        // Empty evidence -> INSUFFICIENT_EVIDENCE
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString())).thenReturn(
                RagResponseDto.builder()
                        .query("Unknown topic")
                        .status("INSUFFICIENT_EVIDENCE")
                        .answerSummary("No matching legal evidence.")
                        .uncertainty(RagUncertaintyDto.builder().insufficientEvidence(true).build())
                        .evidence(List.of())
                        .build()
        );

        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Unknown topic\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("INSUFFICIENT_EVIDENCE"));

        // Python unavailable (503) -> FAILED persisted
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString()))
                .thenThrow(new PythonServiceException("Python AI engine is unreachable", HttpStatus.SERVICE_UNAVAILABLE));

        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Unavailable test\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isServiceUnavailable());

        // Timeout (504) -> FAILED persisted
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString()))
                .thenThrow(new PythonServiceException("Python AI engine request timed out", HttpStatus.GATEWAY_TIMEOUT));

        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Timeout test\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isGatewayTimeout());

        // Invalid response / failed LLM (502) -> FAILED persisted
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString()))
                .thenThrow(new PythonServiceException("Malformed response received from AI engine", HttpStatus.BAD_GATEWAY));

        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Invalid response test\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isBadGateway());

        List<LegalQuery> history = legalQueryRepository.findAllByUserEmailOrderByCreatedAtDesc("p6usera@jura.law");
        assertEquals(4, history.size());
        long failedCount = history.stream().filter(q -> q.getStatus() == QueryStatus.FAILED).count();
        assertEquals(3, failedCount);
    }

    @Test
    void shouldRejectEvidenceOutsideJavaApprovedProvisionVersions() throws Exception {
        UUID unauthorizedVersion = UUID.randomUUID();
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString())).thenReturn(
                RagResponseDto.builder()
                        .query("Scope test")
                        .status("ANSWERED")
                        .answerSummary("Summary")
                        .evidence(List.of(RagEvidenceDto.builder()
                                .chunkId("chunk-bad")
                                .provisionVersionId(unauthorizedVersion.toString())
                                .corpusReleaseId(releaseId.toString())
                                .text("Unauthorized version text")
                                .textResolved(true)
                                .build()))
                        .build()
        );

        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Scope test\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isBadGateway());

        List<LegalQuery> history = legalQueryRepository.findAllByUserEmailOrderByCreatedAtDesc("p6usera@jura.law");
        assertEquals(1, history.size());
        assertEquals(QueryStatus.FAILED, history.get(0).getStatus());
        assertEquals("PYTHON_502", history.get(0).getErrorCode());
    }

    @Test
    void shouldPersistExtendedTerminalStatusesFromPython() throws Exception {
        for (String pyStatus : List.of("PARTIAL_EVIDENCE", "NEEDS_FACTS", "CONFLICT", "OUT_OF_SCOPE", "ANSWER_WITHHELD")) {
            boolean isPartial = "PARTIAL_EVIDENCE".equals(pyStatus);
            when(pythonRagClient.query(any(RagQueryRequest.class), anyString())).thenReturn(
                    RagResponseDto.builder()
                            .query("Extended status " + pyStatus)
                            .status(pyStatus)
                            .answerSummary("Summary for " + pyStatus)
                            .claims(isPartial ? List.of(RagClaimDto.builder().statement("Partial claim").evidenceIds(List.of("chunk-p")).build()) : List.of())
                            .evidence(isPartial ? List.of(RagEvidenceDto.builder().chunkId("chunk-p").corpusReleaseId(releaseId.toString()).provisionVersionId(eligibleVersionId.toString()).text("Evidence text").textResolved(true).build()) : List.of())
                            .build()
            );
            String expectedJavaStatus = switch (pyStatus) {
                case "PARTIAL_EVIDENCE" -> "PARTIAL";
                case "ANSWER_WITHHELD" -> "INSUFFICIENT_EVIDENCE";
                default -> pyStatus;
            };
            mockMvc.perform(post("/api/queries")
                            .header("Authorization", "Bearer " + tokenA)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{\"query\":\"Extended status " + pyStatus + "\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.status").value(expectedJavaStatus));
        }

        List<LegalQuery> history = legalQueryRepository.findAllByUserEmailOrderByCreatedAtDesc("p6usera@jura.law");
        assertEquals(5, history.size());
    }

    @Test
    void shouldEnforceMandatoryTemporalEvaluationAndRejectBypass() throws Exception {
        // 1. Field omitted & no date facts -> NEEDS_FACTS
        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"What applies?\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("NEEDS_FACTS"))
                .andExpect(jsonPath("$.errorCode").value("TEMPORAL_NEEDS_FACTS"));

        // 2. Field explicitly false -> 400 Bad Request
        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"What applies?\",\"applyTemporalFiltering\":false}"))
                .andExpect(status().isBadRequest());

        // 3. Field explicitly true with empty dateFacts -> NEEDS_FACTS
        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"What applies?\",\"applyTemporalFiltering\":true,\"dateFacts\":{}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("NEEDS_FACTS"));

        // 4. Missing preferredDateRole when multiple distinct dates exist -> NEEDS_FACTS
        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"What applies?\",\"dateFacts\":{\"TRANSACTION_DATE\":\"2020-01-01\",\"FILING_DATE\":\"2021-01-01\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("NEEDS_FACTS"));

        // 5. Bypass attempt while supplying other request fields -> 400 Bad Request
        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"What applies?\",\"applyTemporalFiltering\":false,\"topK\":10,\"documentType\":\"STATUTE_PDF\",\"legalStatus\":\"IN_FORCE\"}"))
                .andExpect(status().isBadRequest());

        verifyNoInteractions(pythonRagClient);
    }

    @Test
    void shouldPersistAndReturnCompleteRetrievalTraceOnPostAndGet() throws Exception {
        Map<String, Object> trace = Map.of(
                "retrieval_mode", "hybrid",
                "initial_semantic_results", List.of(Map.of("chunk_id", "c1", "rank", 1, "score", 0.91)),
                "initial_fulltext_results", List.of(Map.of("chunk_id", "c1", "rank", 2, "score", 0.44)),
                "exact_identifier_matches", List.of(Map.of("chunk_id", "c_exact", "canonical_identifier", "SECTION:34", "exact_match_reason", "exact_metadata_match")),
                "fused_results", List.of(Map.of("chunk_id", "c1", "initial_rank", 1, "rrf_score", 0.03252247488101534, "semantic_rank", 1, "semantic_score", 0.91, "full_text_rank", 2, "full_text_score", 0.44)),
                "linked_evidence_included", List.of(Map.of("chunk_id", "c_rel", "relation_id", "rel-1", "relation_type", "REFERS_TO", "expansion_depth", 1))
        );

        when(pythonRagClient.query(any(RagQueryRequest.class), anyString())).thenReturn(
                RagResponseDto.builder()
                        .query("Section 34 jurisdiction")
                        .status("ANSWERED")
                        .answerSummary("District Commission has jurisdiction.")
                        .claims(List.of(RagClaimDto.builder()
                                .statement("District Commission has jurisdiction.")
                                .evidenceIds(List.of("c1"))
                                .build()))
                        .evidence(List.of(
                                RagEvidenceDto.builder().chunkId("c1").pointId("pt-c1").corpusReleaseId(releaseId.toString()).provisionVersionId(eligibleVersionId.toString()).score(0.0325).text("Jurisdiction text").textResolved(true).rrfScore(0.03252247488101534).semanticRank(1).semanticScore(0.91).fullTextRank(2).fullTextScore(0.44).expansionDepth(0).build(),
                                RagEvidenceDto.builder().chunkId("c_rel").pointId("pt-crel").corpusReleaseId(releaseId.toString()).provisionVersionId(eligibleVersionId.toString()).score(0.0).text("Linked text").textResolved(true).rrfScore(null).relationId("rel-1").relationType("REFERS_TO").expansionDepth(1).build()
                        ))
                        .retrievalMetadata(RagRetrievalMetadataDto.builder()
                                .topK(5)
                                .minScore(0.0)
                                .corpusReleaseId(releaseId.toString())
                                .retrievalMode("hybrid")
                                .retrievalTrace(trace)
                                .build())
                        .build()
        );

        MvcResult postResult = mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Section 34 jurisdiction\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.retrievalTrace.retrieval_mode").value("hybrid"))
                .andExpect(jsonPath("$.retrievalTrace.initial_semantic_results[0].score").value(0.91))
                .andExpect(jsonPath("$.retrievalTrace.initial_fulltext_results[0].score").value(0.44))
                .andExpect(jsonPath("$.retrievalTrace.exact_identifier_matches[0].canonical_identifier").value("SECTION:34"))
                .andExpect(jsonPath("$.retrievalTrace.fused_results[0].semantic_score").value(0.91))
                .andExpect(jsonPath("$.retrievalTrace.fused_results[0].full_text_score").value(0.44))
                .andReturn();

        String queryId = objectMapper.readTree(postResult.getResponse().getContentAsString()).get("queryId").asText();

        mockMvc.perform(get("/api/queries/" + queryId)
                        .header("Authorization", "Bearer " + tokenA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.retrievalTrace.retrieval_mode").value("hybrid"))
                .andExpect(jsonPath("$.retrievalTrace.fused_results[0].rrf_score").value(0.03252247488101534))
                .andExpect(jsonPath("$.retrievalTrace.linked_evidence_included[0].relation_id").value("rel-1"));
    }

    @Test
    void shouldRejectExistingDbChunkNotRetrievedForCurrentQuery() throws Exception {
        // chunk-1 and chunk-unretrieved BOTH exist in H2 for releaseId & eligibleVersionId,
        // but Query A only retrieved chunk-1 while the claim references chunk-unretrieved.
        when(pythonRagClient.query(any(RagQueryRequest.class), anyString())).thenReturn(
                RagResponseDto.builder()
                        .query("Section 34")
                        .status("ANSWERED")
                        .answerSummary("Summary")
                        .claims(List.of(RagClaimDto.builder()
                                .statement("Claim referencing unretrieved chunk")
                                .evidenceIds(List.of("chunk-unretrieved"))
                                .build()))
                        .evidence(List.of(RagEvidenceDto.builder()
                                .chunkId("chunk-1")
                                .pointId("pt-1")
                                .corpusReleaseId(releaseId.toString())
                                .provisionVersionId(eligibleVersionId.toString())
                                .text("District Commission hears claims up to 50 lakh.")
                                .textResolved(true)
                                .build()))
                        .build()
        );

        mockMvc.perform(post("/api/queries")
                        .header("Authorization", "Bearer " + tokenA)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"query\":\"Section 34\",\"dateFacts\":{\"QUERY_REFERENCE_DATE\":\"2024-01-01\"}}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("INSUFFICIENT_EVIDENCE"))
                .andExpect(jsonPath("$.claims[0].validation_status").value("INVALID_EVIDENCE_REFERENCE"))
                .andExpect(jsonPath("$.validationSummary.rejected_evidence_ids[0]").value("chunk-unretrieved"));
    }
}
