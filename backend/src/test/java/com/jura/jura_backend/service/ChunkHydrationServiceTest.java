package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.ChunkHydrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkHydrationResponse;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import com.jura.jura_backend.exception.ResourceNotFoundException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.LegalChunkRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.when;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@ExtendWith(MockitoExtension.class)
class ChunkHydrationServiceTest {

    @Mock
    private CorpusReleaseRepository corpusReleaseRepository;

    @Mock
    private LegalChunkRepository legalChunkRepository;

    @InjectMocks
    private ChunkHydrationService chunkHydrationService;

    @Test
    void shouldHydrateChunksScopedToReleaseAndReportMissingIds() {
        UUID releaseId = UUID.randomUUID();
        UUID instId = UUID.randomUUID();
        UUID provId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        UUID docId = UUID.randomUUID();
        UUID pointId = UUID.randomUUID();

        LegalChunk chunk = LegalChunk.builder()
                .id(UUID.randomUUID())
                .chunkId("chunk-1")
                .qdrantPointId(pointId)
                .instrument(Instrument.builder().id(instId).build())
                .provision(Provision.builder().id(provId).build())
                .provisionVersion(ProvisionVersion.builder().id(verId).build())
                .sourceDocument(SourceDocument.builder().id(docId).build())
                .corpusRelease(CorpusRelease.builder().id(releaseId).build())
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 34")
                .pageStart(18)
                .pageEnd(18)
                .chunkIndex(0)
                .totalChunksInUnit(1)
                .chunkText("Authoritative Section 34 text.")
                .build();

        when(corpusReleaseRepository.existsById(releaseId)).thenReturn(true);
        when(legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(eq(releaseId), any()))
                .thenReturn(List.of(chunk));

        ChunkHydrationResponse response = chunkHydrationService.hydrateChunks(
                ChunkHydrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunkIds(List.of("chunk-1", "chunk-missing"))
                        .build()
        );

        assertEquals(releaseId, response.getCorpusReleaseId());
        assertEquals(1, response.getChunks().size());
        assertEquals("Authoritative Section 34 text.", response.getChunks().get(0).getChunkText());
        assertEquals(verId, response.getChunks().get(0).getProvisionVersionId());
        assertEquals(List.of("chunk-missing"), response.getMissingChunkIds());
    }

    @Test
    void shouldRejectUnknownCorpusReleaseId() {
        UUID unknownRelease = UUID.randomUUID();
        when(corpusReleaseRepository.existsById(unknownRelease)).thenReturn(false);

        assertThrows(ResourceNotFoundException.class, () ->
                chunkHydrationService.hydrateChunks(
                        ChunkHydrationRequest.builder()
                                .corpusReleaseId(unknownRelease)
                                .chunkIds(List.of("chunk-1"))
                                .build()
                ));
    }
}
