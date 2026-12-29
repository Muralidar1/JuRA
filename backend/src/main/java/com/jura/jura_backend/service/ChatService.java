package com.jura.jura_backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.client.PythonRagClient;
import com.jura.jura_backend.dto.chat.ChatMessageResponse;
import com.jura.jura_backend.dto.chat.ChatResponse;
import com.jura.jura_backend.dto.chat.ChatSessionResponse;
import com.jura.jura_backend.dto.chat.SendMessageRequest;
import com.jura.jura_backend.dto.rag.ChatTurnDto;
import com.jura.jura_backend.dto.rag.CitationResponse;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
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
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;

@Slf4j
@Service
@RequiredArgsConstructor
public class ChatService {

    private final ChatSessionRepository chatSessionRepository;
    private final ChatMessageRepository chatMessageRepository;
    private final UserRepository userRepository;
    private final CorpusReleaseRepository corpusReleaseRepository;
    private final PythonRagClient pythonRagClient;
    private final ObjectMapper objectMapper;

    @Transactional
    public ChatSessionResponse createSession(String email, String title) {
        User user = userRepository.findByEmail(email)
                .orElseThrow(() -> new ResourceNotFoundException("User not found with email: " + email));

        String sessionTitle = (title != null && !title.isBlank()) ? title.trim() : "New Chat";

        ChatSession session = ChatSession.builder()
                .id(UUID.randomUUID())
                .user(user)
                .title(sessionTitle)
                .createdAt(Instant.now())
                .build();

        ChatSession savedSession = chatSessionRepository.save(session);
        log.info("Created chat session {} for user {}", savedSession.getId(), email);

        return ChatSessionResponse.fromEntity(savedSession);
    }

    @Transactional(readOnly = true)
    public List<ChatSessionResponse> getUserSessions(String email) {
        return chatSessionRepository.findAllByUserEmailOrderByCreatedAtDesc(email)
                .stream()
                .map(ChatSessionResponse::fromEntity)
                .collect(Collectors.toList());
    }

    @Transactional(readOnly = true)
    public List<ChatMessageResponse> getSessionMessages(String email, UUID sessionId) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Chat session not found with ID: " + sessionId));

        if (!session.getUser().getEmail().equalsIgnoreCase(email)) {
            log.warn("Unauthorized access attempt to session {} by user {}", sessionId, email);
            throw new ForbiddenOperationException("You do not have access to this chat session");
        }

        return chatMessageRepository.findAllByChatSessionIdOrderByCreatedAtAsc(sessionId)
                .stream()
                .map(ChatMessageResponse::fromEntity)
                .collect(Collectors.toList());
    }

    @Transactional
    public ChatResponse sendMessage(String email, UUID sessionId, SendMessageRequest request) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new ResourceNotFoundException("Chat session not found with ID: " + sessionId));

        if (!session.getUser().getEmail().equalsIgnoreCase(email)) {
            log.warn("Unauthorized message post attempt to session {} by user {}", sessionId, email);
            throw new ForbiddenOperationException("You do not have access to this chat session");
        }

        // Resolve authoritative corpus release before persisting or calling Python
        CorpusRelease corpusRelease = resolveTargetCorpusRelease(request.getCorpusReleaseId());

        // 1. Persist user message
        String cleanedQuery = request.getContent().trim();
        ChatMessage userMessage = ChatMessage.builder()
                .id(UUID.randomUUID())
                .chatSession(session)
                .role("USER")
                .citation(null)
                .content(cleanedQuery)
                .createdAt(Instant.now())
                .build();

        chatMessageRepository.save(userMessage);

        // 2. If session title is default "New Chat", generate title from user query
        if ("New Chat".equalsIgnoreCase(session.getTitle())) {
            String newTitle = cleanedQuery;
            if (newTitle.length() > 60) {
                newTitle = newTitle.substring(0, 57) + "...";
            }
            session.setTitle(newTitle);
            chatSessionRepository.save(session);
        }

        // 3. Build Phase 5 Python RAG request
        Map<String, Object> filters = buildFilters(request.getDocumentType(), request.getLegalStatus());
        RagQueryRequest ragRequest = RagQueryRequest.builder()
                .query(cleanedQuery)
                .corpusReleaseId(corpusRelease.getId())
                .topK(request.getLimit() != null ? request.getLimit() : 5)
                .minScore(request.getMinScore())
                .filters(filters)
                .build();

        // 4. Query Python AI engine
        RagResponseDto ragResponse = pythonRagClient.query(ragRequest);

        // 5. Map authoritative evidence & structured RAG metadata without fabricating citations
        List<RagEvidenceDto> evidenceList = ragResponse.getEvidence() != null
                ? ragResponse.getEvidence()
                : List.of();
        List<RagClaimDto> claimsList = ragResponse.getClaims() != null
                ? ragResponse.getClaims()
                : List.of();

        List<CitationResponse> clientCitations = evidenceList.stream()
                .map(CitationResponse::fromRagEvidence)
                .collect(Collectors.toList());

        Map<String, Object> persistedPayload = new LinkedHashMap<>();
        persistedPayload.put("status", ragResponse.getStatus());
        persistedPayload.put("disclaimer", ragResponse.getDisclaimer());
        persistedPayload.put("claims", claimsList);
        persistedPayload.put("uncertainty", ragResponse.getUncertainty());
        persistedPayload.put("retrieval_metadata", ragResponse.getRetrievalMetadata());
        persistedPayload.put("evidence", evidenceList);
        JsonNode citationJsonNode = objectMapper.valueToTree(persistedPayload);

        // 6. Persist assistant message
        ChatMessage assistantMessage = ChatMessage.builder()
                .id(UUID.randomUUID())
                .chatSession(session)
                .role("ASSISTANT")
                .citation(citationJsonNode)
                .content(ragResponse.getAnswerSummary())
                .createdAt(Instant.now())
                .build();

        ChatMessage savedAssistantMessage = chatMessageRepository.save(assistantMessage);

        log.info("Saved AI response message {} for session {} (release={}, status={})",
                savedAssistantMessage.getId(), sessionId, corpusRelease.getId(), ragResponse.getStatus());

        return ChatResponse.builder()
                .message(ChatMessageResponse.fromEntity(savedAssistantMessage))
                .status(ragResponse.getStatus())
                .disclaimer(ragResponse.getDisclaimer())
                .claims(claimsList)
                .uncertainty(ragResponse.getUncertainty())
                .retrievalMetadata(ragResponse.getRetrievalMetadata())
                .evidence(evidenceList)
                .citations(clientCitations)
                .build();
    }

    private CorpusRelease resolveTargetCorpusRelease(UUID requestedReleaseId) {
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
                .orElseThrow(() -> new InvalidRequestException(
                        "No published corpus release is available for RAG queries"
                ));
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
