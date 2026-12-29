package com.jura.jura_backend.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.client.PythonRagClient;
import com.jura.jura_backend.dto.chat.ChatResponse;
import com.jura.jura_backend.dto.chat.ChatSessionResponse;
import com.jura.jura_backend.dto.chat.SendMessageRequest;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.dto.rag.RagRetrievalMetadataDto;
import com.jura.jura_backend.dto.rag.RagUncertaintyDto;
import com.jura.jura_backend.entity.ChatMessage;
import com.jura.jura_backend.entity.ChatSession;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.User;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.exception.ForbiddenOperationException;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.exception.ResourceNotFoundException;
import com.jura.jura_backend.repository.ChatMessageRepository;
import com.jura.jura_backend.repository.ChatSessionRepository;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.UserRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.Spy;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@ExtendWith(MockitoExtension.class)
class ChatServiceTest {

    @Mock
    private ChatSessionRepository chatSessionRepository;

    @Mock
    private ChatMessageRepository chatMessageRepository;

    @Mock
    private UserRepository userRepository;

    @Mock
    private CorpusReleaseRepository corpusReleaseRepository;

    @Mock
    private PythonRagClient pythonRagClient;

    @Spy
    private ObjectMapper objectMapper = new ObjectMapper();

    @InjectMocks
    private ChatService chatService;

    private User sampleUser;
    private ChatSession sampleSession;
    private UUID sessionId;
    private UUID releaseId;
    private CorpusRelease publishedRelease;

    @BeforeEach
    void setUp() {
        sessionId = UUID.randomUUID();
        releaseId = UUID.randomUUID();
        sampleUser = User.builder()
                .email("advocate@jura.law")
                .name("Adv. Sharma")
                .passwordHash("pass")
                .role("USER")
                .createdAt(Instant.now())
                .build();

        sampleSession = ChatSession.builder()
                .id(sessionId)
                .user(sampleUser)
                .title("New Chat")
                .createdAt(Instant.now())
                .build();

        publishedRelease = CorpusRelease.builder()
                .id(releaseId)
                .releaseTag("rel-2026-01")
                .title("Published Release 2026.01")
                .status(CorpusReleaseStatus.PUBLISHED)
                .createdBy("admin@jura.law")
                .createdAt(Instant.now())
                .publishedAt(Instant.now())
                .build();
    }

    @Test
    void shouldCreateChatSessionSuccessfully() {
        when(userRepository.findByEmail("advocate@jura.law")).thenReturn(Optional.of(sampleUser));
        when(chatSessionRepository.save(any(ChatSession.class))).thenReturn(sampleSession);

        ChatSessionResponse response = chatService.createSession("advocate@jura.law", "Property Law Query");

        assertNotNull(response);
        assertEquals(sessionId, response.getId());
    }

    @Test
    void shouldPreventUnauthorizedUserFromReadingSessionMessages() {
        when(chatSessionRepository.findById(sessionId)).thenReturn(Optional.of(sampleSession));

        assertThrows(ForbiddenOperationException.class,
                () -> chatService.getSessionMessages("stranger@jura.law", sessionId));
    }

    @Test
    void shouldSendMessageWithPublishedReleaseAndPreserveStructuredClaimsAndEvidence() {
        SendMessageRequest request = SendMessageRequest.builder()
                .content("What is punishment for murder?")
                .limit(5)
                .build();

        RagEvidenceDto evidenceDto = RagEvidenceDto.builder()
                .chunkId("chunk-bns-103")
                .pointId("pt-1")
                .score(0.92)
                .documentId("doc-bns")
                .provisionId("prov-103")
                .provisionVersionId("ver-103")
                .corpusReleaseId(releaseId.toString())
                .sectionNumber("Section 103")
                .pageStart(42)
                .pageEnd(42)
                .legalStatus("IN_FORCE")
                .text("Whoever commits murder shall be punished with death or imprisonment for life.")
                .textResolved(true)
                .build();

        RagClaimDto claimDto = RagClaimDto.builder()
                .statement("Murder is punishable by death or life imprisonment under Section 103.")
                .evidenceIds(List.of("chunk-bns-103"))
                .build();

        RagResponseDto ragResponse = RagResponseDto.builder()
                .query(request.getContent())
                .status("ANSWERED")
                .answerSummary("Under Section 103, murder is punishable with death or imprisonment for life.")
                .disclaimer("Legal research summary only.")
                .claims(List.of(claimDto))
                .uncertainty(RagUncertaintyDto.builder().insufficientEvidence(false).build())
                .retrievalMetadata(RagRetrievalMetadataDto.builder()
                        .topK(5)
                        .minScore(0.25)
                        .corpusReleaseId(releaseId.toString())
                        .build())
                .evidence(List.of(evidenceDto))
                .build();

        when(chatSessionRepository.findById(sessionId)).thenReturn(Optional.of(sampleSession));
        when(corpusReleaseRepository.findFirstByStatusOrderByPublishedAtDesc(CorpusReleaseStatus.PUBLISHED))
                .thenReturn(Optional.of(publishedRelease));
        when(pythonRagClient.query(any(RagQueryRequest.class))).thenReturn(ragResponse);
        when(chatMessageRepository.save(any(ChatMessage.class))).thenAnswer(inv -> inv.getArgument(0));

        ChatResponse response = chatService.sendMessage("advocate@jura.law", sessionId, request);

        ArgumentCaptor<RagQueryRequest> reqCaptor = ArgumentCaptor.forClass(RagQueryRequest.class);
        verify(pythonRagClient).query(reqCaptor.capture());
        assertEquals(releaseId, reqCaptor.getValue().getCorpusReleaseId());
        assertEquals(5, reqCaptor.getValue().getTopK());

        assertNotNull(response);
        assertEquals("ANSWERED", response.getStatus());
        assertEquals("Legal research summary only.", response.getDisclaimer());
        assertEquals(1, response.getClaims().size());
        assertEquals(List.of("chunk-bns-103"), response.getClaims().get(0).getEvidenceIds());
        assertEquals(1, response.getCitations().size());
        assertEquals("chunk-bns-103", response.getCitations().get(0).getChunkId());
        assertEquals("Section 103", response.getCitations().get(0).getArticleOrSection());
        assertEquals(42, response.getCitations().get(0).getPage());
        verify(chatMessageRepository, times(2)).save(any(ChatMessage.class));
    }

    @Test
    void shouldPropagateInsufficientEvidenceResponseCleanly() {
        SendMessageRequest request = SendMessageRequest.builder()
                .content("Unknown rule")
                .corpusReleaseId(releaseId)
                .build();

        RagResponseDto ragResponse = RagResponseDto.builder()
                .query("Unknown rule")
                .status("INSUFFICIENT_EVIDENCE")
                .answerSummary("No sufficiently grounded legal evidence was available.")
                .disclaimer("Legal research summary only.")
                .claims(List.of())
                .uncertainty(RagUncertaintyDto.builder()
                        .insufficientEvidence(true)
                        .missingInformation(List.of("No matching legal provisions."))
                        .build())
                .evidence(List.of())
                .build();

        when(chatSessionRepository.findById(sessionId)).thenReturn(Optional.of(sampleSession));
        when(corpusReleaseRepository.findById(releaseId)).thenReturn(Optional.of(publishedRelease));
        when(pythonRagClient.query(any())).thenReturn(ragResponse);
        when(chatMessageRepository.save(any(ChatMessage.class))).thenAnswer(inv -> inv.getArgument(0));

        ChatResponse response = chatService.sendMessage("advocate@jura.law", sessionId, request);

        assertEquals("INSUFFICIENT_EVIDENCE", response.getStatus());
        assertTrue(response.getUncertainty().isInsufficientEvidence());
        assertTrue(response.getClaims().isEmpty());
    }

    @Test
    void shouldFailWhenNoPublishedCorpusReleaseExistsOrRequestedReleaseIsDraft() {
        SendMessageRequest reqNoRelease = SendMessageRequest.builder().content("Test query").build();
        when(chatSessionRepository.findById(sessionId)).thenReturn(Optional.of(sampleSession));
        when(corpusReleaseRepository.findFirstByStatusOrderByPublishedAtDesc(CorpusReleaseStatus.PUBLISHED))
                .thenReturn(Optional.empty());

        assertThrows(InvalidRequestException.class,
                () -> chatService.sendMessage("advocate@jura.law", sessionId, reqNoRelease));
        verifyNoInteractions(pythonRagClient);

        UUID draftId = UUID.randomUUID();
        CorpusRelease draft = CorpusRelease.builder()
                .id(draftId)
                .releaseTag("draft-1")
                .title("Draft")
                .status(CorpusReleaseStatus.DRAFT)
                .createdBy("admin@jura.law")
                .createdAt(Instant.now())
                .build();
        when(corpusReleaseRepository.findById(draftId)).thenReturn(Optional.of(draft));

        SendMessageRequest reqDraft = SendMessageRequest.builder()
                .content("Test query")
                .corpusReleaseId(draftId)
                .build();
        assertThrows(InvalidRequestException.class,
                () -> chatService.sendMessage("advocate@jura.law", sessionId, reqDraft));

        UUID missingId = UUID.randomUUID();
        when(corpusReleaseRepository.findById(missingId)).thenReturn(Optional.empty());
        assertThrows(ResourceNotFoundException.class,
                () -> chatService.sendMessage("advocate@jura.law", sessionId,
                        SendMessageRequest.builder().content("Test query").corpusReleaseId(missingId).build()));
    }
}
