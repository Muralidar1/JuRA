package com.jura.jura_backend.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.dto.query.LegalQueryResponse;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.dto.rag.RagRetrievalMetadataDto;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.LegalQuery;
import com.jura.jura_backend.entity.User;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.exception.PythonServiceException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.LegalQueryRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import com.jura.jura_backend.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.Spy;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.Instant;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class QueryPersistenceServiceTest {

    @Mock
    private LegalQueryRepository legalQueryRepository;

    @Mock
    private UserRepository userRepository;

    @Mock
    private CorpusReleaseRepository corpusReleaseRepository;

    @Mock
    private ReleaseProvisionRepository releaseProvisionRepository;

    @Mock
    private LegalChunkRepository legalChunkRepository;

    @Spy
    private ObjectMapper objectMapper = new ObjectMapper();

    private GroundingValidationService groundingValidationService;
    private QueryPersistenceService service;

    private UUID queryId;
    private UUID releaseId;
    private UUID eligibleVerId;
    private LegalQuery processingQuery;

    @BeforeEach
    void setUp() {
        groundingValidationService = new GroundingValidationService(legalChunkRepository);
        service = new QueryPersistenceService(
                legalQueryRepository,
                userRepository,
                corpusReleaseRepository,
                releaseProvisionRepository,
                groundingValidationService,
                objectMapper
        );
        queryId = UUID.randomUUID();
        releaseId = UUID.randomUUID();
        eligibleVerId = UUID.randomUUID();

        User user = User.builder().email("user@jura.law").name("User").passwordHash("h").role("USER").build();
        CorpusRelease release = CorpusRelease.builder()
                .id(releaseId)
                .releaseTag("rel-1")
                .title("Rel 1")
                .status(CorpusReleaseStatus.PUBLISHED)
                .createdBy("admin@jura.law")
                .createdAt(Instant.now())
                .build();

        processingQuery = LegalQuery.builder()
                .id(queryId)
                .user(user)
                .corpusRelease(release)
                .correlationId("corr-1")
                .originalQuery("Test question")
                .status(QueryStatus.PROCESSING)
                .createdAt(Instant.now())
                .processingStartedAt(Instant.now())
                .updatedAt(Instant.now())
                .build();
    }

    @ParameterizedTest
    @CsvSource({
            "ANSWERED, INSUFFICIENT_EVIDENCE",
            "PARTIAL_EVIDENCE, INSUFFICIENT_EVIDENCE",
            "PARTIAL, INSUFFICIENT_EVIDENCE",
            "NEEDS_FACTS, NEEDS_FACTS",
            "CONFLICT, CONFLICT",
            "INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE",
            "OUT_OF_SCOPE, OUT_OF_SCOPE",
            "ANSWER_WITHHELD, INSUFFICIENT_EVIDENCE",
            "FAILED, FAILED",
            "UNKNOWN_CUSTOM_STATUS, FAILED"
    })
    void shouldMapAllTerminalStatusesAndUnknownToFailed(String pythonStatus, QueryStatus expectedStatus) {
        when(legalQueryRepository.findById(queryId)).thenReturn(Optional.of(processingQuery));
        when(legalQueryRepository.save(any(LegalQuery.class))).thenAnswer(inv -> inv.getArgument(0));

        RagResponseDto dto = RagResponseDto.builder()
                .query("Test question")
                .status(pythonStatus)
                .answerSummary("Summary")
                .evidence(List.of())
                .build();

        LegalQueryResponse res = service.completeQuery(queryId, releaseId, List.of(eligibleVerId), dto);
        assertEquals(expectedStatus, res.getStatus());
    }

    @ParameterizedTest
    @NullAndEmptySource
    @ValueSource(strings = {"   "})
    void shouldMapNullOrBlankPythonStatusToFailed(String pythonStatus) {
        when(legalQueryRepository.findById(queryId)).thenReturn(Optional.of(processingQuery));
        when(legalQueryRepository.save(any(LegalQuery.class))).thenAnswer(inv -> inv.getArgument(0));

        RagResponseDto dto = RagResponseDto.builder()
                .query("Test question")
                .status(pythonStatus)
                .answerSummary("Summary")
                .evidence(List.of())
                .build();

        LegalQueryResponse res = service.completeQuery(queryId, releaseId, List.of(eligibleVerId), dto);
        assertEquals(QueryStatus.FAILED, res.getStatus());
    }

    @Test
    void shouldEnforceLifecycleTransitionGuardsAndPreventOverwritingTerminalStates() {
        processingQuery.setStatus(QueryStatus.ANSWERED);
        when(legalQueryRepository.findById(queryId)).thenReturn(Optional.of(processingQuery));

        assertThrows(IllegalStateException.class, () -> service.markProcessing(queryId));
        assertThrows(IllegalStateException.class, () -> service.completeQuery(
                queryId, releaseId, List.of(eligibleVerId),
                RagResponseDto.builder().status("ANSWERED").answerSummary("x").build()
        ));
        assertThrows(IllegalStateException.class, () -> service.failQuery(queryId, "ERR", "msg"));

        processingQuery.setStatus(QueryStatus.PENDING);
        assertThrows(IllegalStateException.class, () -> service.completeQuery(
                queryId, releaseId, List.of(eligibleVerId),
                RagResponseDto.builder().status("ANSWERED").answerSummary("x").build()
        ));

        service.markProcessing(queryId);
        assertEquals(QueryStatus.PROCESSING, processingQuery.getStatus());
        verify(legalQueryRepository, times(1)).save(processingQuery);
    }

    @Test
    void shouldValidateEligibleVersionAndReleaseBoundariesStrictly() {
        when(legalQueryRepository.findById(queryId)).thenReturn(Optional.of(processingQuery));
        when(legalQueryRepository.save(any(LegalQuery.class))).thenAnswer(inv -> inv.getArgument(0));

        RagEvidenceDto validEvidence = RagEvidenceDto.builder()
                .chunkId("c-1")
                .corpusReleaseId(releaseId.toString())
                .provisionVersionId(eligibleVerId.toString())
                .text("Valid text")
                .textResolved(true)
                .build();

        // 1. Empty eligible list + empty evidence -> accepted
        LegalQueryResponse emptyOk = service.completeQuery(
                queryId, releaseId, Collections.emptyList(),
                RagResponseDto.builder().status("INSUFFICIENT_EVIDENCE").answerSummary("None").evidence(List.of()).build()
        );
        assertEquals(QueryStatus.INSUFFICIENT_EVIDENCE, emptyOk.getStatus());

        // Reset to PROCESSING for remaining checks
        processingQuery.setStatus(QueryStatus.PROCESSING);

        // 2. Empty eligible list + non-empty evidence -> rejected
        assertThrows(PythonServiceException.class, () -> service.completeQuery(
                queryId, releaseId, Collections.emptyList(),
                RagResponseDto.builder().status("ANSWERED").answerSummary("Bad").evidence(List.of(validEvidence)).build()
        ));

        // 3. Null eligible list -> rejected safely
        assertThrows(PythonServiceException.class, () -> service.completeQuery(
                queryId, releaseId, null,
                RagResponseDto.builder().status("INSUFFICIENT_EVIDENCE").answerSummary("None").evidence(List.of()).build()
        ));

        // 4. Evidence from another provision version -> rejected
        RagEvidenceDto wrongVersion = RagEvidenceDto.builder()
                .chunkId("c-2")
                .corpusReleaseId(releaseId.toString())
                .provisionVersionId(UUID.randomUUID().toString())
                .text("Wrong version")
                .textResolved(true)
                .build();
        assertThrows(PythonServiceException.class, () -> service.completeQuery(
                queryId, releaseId, List.of(eligibleVerId),
                RagResponseDto.builder().status("ANSWERED").answerSummary("Bad").evidence(List.of(wrongVersion)).build()
        ));

        // 5. Evidence from another corpus release -> rejected
        RagEvidenceDto wrongRelease = RagEvidenceDto.builder()
                .chunkId("c-3")
                .corpusReleaseId(UUID.randomUUID().toString())
                .provisionVersionId(eligibleVerId.toString())
                .text("Wrong release")
                .textResolved(true)
                .build();
        assertThrows(PythonServiceException.class, () -> service.completeQuery(
                queryId, releaseId, List.of(eligibleVerId),
                RagResponseDto.builder()
                        .status("ANSWERED")
                        .answerSummary("Bad")
                        .retrievalMetadata(RagRetrievalMetadataDto.builder().corpusReleaseId(releaseId.toString()).build())
                        .evidence(List.of(wrongRelease))
                        .build()
        ));
    }
}
