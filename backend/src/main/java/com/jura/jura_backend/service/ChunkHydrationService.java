package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.ChunkHydrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkHydrationResponse;
import com.jura.jura_backend.dto.corpus.HydratedChunkDto;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.exception.ResourceNotFoundException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.LegalChunkRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class ChunkHydrationService {

    private final CorpusReleaseRepository corpusReleaseRepository;
    private final LegalChunkRepository legalChunkRepository;

    @Transactional(readOnly = true)
    public ChunkHydrationResponse hydrateChunks(ChunkHydrationRequest request) {
        UUID releaseId = request.getCorpusReleaseId();
        if (!corpusReleaseRepository.existsById(releaseId)) {
            throw new ResourceNotFoundException("CorpusRelease not found: " + releaseId);
        }

        Set<String> requestedOrder = new LinkedHashSet<>();
        for (String rawId : request.getChunkIds()) {
            if (rawId != null && !rawId.isBlank()) {
                requestedOrder.add(rawId.trim());
            }
        }

        List<LegalChunk> found = legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(releaseId, requestedOrder);
        Map<String, LegalChunk> byChunkId = new LinkedHashMap<>();
        for (LegalChunk chunk : found) {
            if (chunk.getCorpusRelease() != null && releaseId.equals(chunk.getCorpusRelease().getId())) {
                byChunkId.put(chunk.getChunkId(), chunk);
            }
        }

        List<HydratedChunkDto> hydrated = new ArrayList<>();
        List<String> missing = new ArrayList<>();
        for (String chunkId : requestedOrder) {
            LegalChunk chunk = byChunkId.get(chunkId);
            if (chunk == null) {
                missing.add(chunkId);
                continue;
            }
            hydrated.add(toDto(chunk));
        }

        return ChunkHydrationResponse.builder()
                .corpusReleaseId(releaseId)
                .chunks(hydrated)
                .missingChunkIds(missing)
                .build();
    }

    private HydratedChunkDto toDto(LegalChunk chunk) {
        return HydratedChunkDto.builder()
                .chunkId(chunk.getChunkId())
                .qdrantPointId(chunk.getQdrantPointId())
                .instrumentId(chunk.getInstrument().getId())
                .provisionId(chunk.getProvision().getId())
                .provisionVersionId(chunk.getProvisionVersion().getId())
                .sourceDocumentId(chunk.getSourceDocument().getId())
                .corpusReleaseId(chunk.getCorpusRelease().getId())
                .unitType(chunk.getUnitType())
                .chapter(chunk.getChapter())
                .sectionOrRule(chunk.getSectionOrRule())
                .heading(chunk.getHeading())
                .pageStart(chunk.getPageStart())
                .pageEnd(chunk.getPageEnd())
                .chunkIndex(chunk.getChunkIndex())
                .totalChunksInUnit(chunk.getTotalChunksInUnit())
                .chunkText(chunk.getChunkText())
                .build();
    }
}
