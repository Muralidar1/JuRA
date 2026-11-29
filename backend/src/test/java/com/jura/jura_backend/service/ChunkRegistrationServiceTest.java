package com.jura.jura_backend.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationItemDto;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationResponse;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import com.jura.jura_backend.exception.DuplicateResourceException;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.exception.ResourceNotFoundException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.InstrumentRepository;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.ProvisionRepository;
import com.jura.jura_backend.repository.ProvisionVersionRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import com.jura.jura_backend.repository.SourceDocumentRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@ExtendWith(MockitoExtension.class)
class ChunkRegistrationServiceTest {

    @Mock private CorpusReleaseRepository corpusReleaseRepository;
    @Mock private InstrumentRepository instrumentRepository;
    @Mock private ProvisionRepository provisionRepository;
    @Mock private ProvisionVersionRepository provisionVersionRepository;
    @Mock private SourceDocumentRepository sourceDocumentRepository;
    @Mock private ReleaseProvisionRepository releaseProvisionRepository;
    @Mock private LegalChunkRepository legalChunkRepository;

    private ChunkRegistrationService service;

    private UUID releaseId;
    private UUID instId;
    private UUID provId;
    private UUID verId;
    private UUID docId;
    private UUID pointId;

    private CorpusRelease release;
    private Instrument instrument;
    private Provision provision;
    private ProvisionVersion version;
    private SourceDocument document;

    @BeforeEach
    void setUp() {
        service = new ChunkRegistrationService(
                corpusReleaseRepository,
                instrumentRepository,
                provisionRepository,
                provisionVersionRepository,
                sourceDocumentRepository,
                releaseProvisionRepository,
                legalChunkRepository,
                new ObjectMapper()
        );

        releaseId = UUID.randomUUID();
        instId = UUID.randomUUID();
        provId = UUID.randomUUID();
        verId = UUID.randomUUID();
        docId = UUID.randomUUID();
        pointId = UUID.randomUUID();

        release = CorpusRelease.builder().id(releaseId).build();
        instrument = Instrument.builder().id(instId).build();
        provision = Provision.builder().id(provId).instrument(instrument).build();
        document = SourceDocument.builder().id(docId).instrument(instrument).build();
        version = ProvisionVersion.builder()
                .id(verId)
                .instrument(instrument)
                .provision(provision)
                .sourceDocument(document)
                .build();

        lenient().when(corpusReleaseRepository.findById(releaseId)).thenReturn(Optional.of(release));
        lenient().when(instrumentRepository.findById(instId)).thenReturn(Optional.of(instrument));
        lenient().when(provisionRepository.findById(provId)).thenReturn(Optional.of(provision));
        lenient().when(provisionVersionRepository.findById(verId)).thenReturn(Optional.of(version));
        lenient().when(sourceDocumentRepository.findById(docId)).thenReturn(Optional.of(document));
        lenient().when(releaseProvisionRepository.existsByCorpusReleaseIdAndProvisionVersionId(releaseId, verId))
                .thenReturn(true);
    }

    private ChunkRegistrationItemDto sampleItem(String chunkId, String text) {
        return ChunkRegistrationItemDto.builder()
                .chunkId(chunkId)
                .qdrantPointId(pointId)
                .instrumentId(instId)
                .provisionId(provId)
                .provisionVersionId(verId)
                .sourceDocumentId(docId)
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 34")
                .subsections(List.of("(1)"))
                .pageStart(18)
                .pageEnd(18)
                .chunkIndex(0)
                .totalChunksInUnit(1)
                .chunkText(text)
                .build();
    }

    @Test
    void shouldRegisterNewChunkAndHandleIdenticalDuplicateIdempotently() {
        ChunkRegistrationItemDto item = sampleItem("chunk-1", "Section 34 text.");
        when(legalChunkRepository.findByChunkId("chunk-1")).thenReturn(Optional.empty());
        when(legalChunkRepository.findByQdrantPointId(pointId)).thenReturn(Optional.empty());

        ChunkRegistrationResponse res = service.registerChunks(
                ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of(item, item)) // identical duplicate in same batch
                        .build()
        );

        assertTrue(res.isAllSucceeded());
        assertEquals(List.of("chunk-1"), res.getRegisteredChunkIds());
        assertTrue(res.getAlreadyExistingChunkIds().isEmpty());
        verify(legalChunkRepository).save(any(LegalChunk.class));

        // Second call with identical existing DB record -> idempotent alreadyExistingChunkIds
        LegalChunk existing = LegalChunk.builder()
                .chunkId("chunk-1")
                .qdrantPointId(pointId)
                .instrument(instrument)
                .provision(provision)
                .provisionVersion(version)
                .sourceDocument(document)
                .corpusRelease(release)
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 34")
                .subsections(new ObjectMapper().createArrayNode().add("(1)"))
                .pageStart(18)
                .pageEnd(18)
                .chunkIndex(0)
                .totalChunksInUnit(1)
                .chunkText("Section 34 text.")
                .parsedConfidently(Boolean.TRUE)
                .build();
        when(legalChunkRepository.findByChunkId("chunk-1")).thenReturn(Optional.of(existing));

        ChunkRegistrationResponse resDup = service.registerChunks(
                ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of(item))
                        .build()
        );
        assertEquals(List.of("chunk-1"), resDup.getAlreadyExistingChunkIds());
        assertTrue(resDup.getRegisteredChunkIds().isEmpty());
    }

    @Test
    void shouldRejectConflictingTextOrProvenanceWithoutOverwriting() {
        LegalChunk existing = LegalChunk.builder()
                .chunkId("chunk-1")
                .qdrantPointId(pointId)
                .instrument(instrument)
                .provision(provision)
                .provisionVersion(version)
                .sourceDocument(document)
                .corpusRelease(release)
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 34")
                .pageStart(18)
                .pageEnd(18)
                .chunkIndex(0)
                .totalChunksInUnit(1)
                .chunkText("Original authoritative text.")
                .build();
        when(legalChunkRepository.findByChunkId("chunk-1")).thenReturn(Optional.of(existing));

        assertThrows(DuplicateResourceException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of(sampleItem("chunk-1", "ALTERED text.")))
                        .build()));

        // Conflicting duplicate inside same batch
        assertThrows(DuplicateResourceException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of(
                                sampleItem("chunk-2", "Text A"),
                                sampleItem("chunk-2", "Text B")
                        ))
                        .build()));

        // Conflicting chapter, heading, subsections, and parsedConfidently against existing DB record
        ChunkRegistrationItemDto diffChapter = sampleItem("chunk-1", "Original authoritative text.");
        diffChapter.setChapter("Chapter V");
        assertThrows(DuplicateResourceException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId).chunks(List.of(diffChapter)).build()));

        ChunkRegistrationItemDto diffHeading = sampleItem("chunk-1", "Original authoritative text.");
        diffHeading.setHeading("Different Heading");
        assertThrows(DuplicateResourceException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId).chunks(List.of(diffHeading)).build()));

        ChunkRegistrationItemDto diffSubsections = sampleItem("chunk-1", "Original authoritative text.");
        diffSubsections.setSubsections(List.of("(1)", "(2)"));
        assertThrows(DuplicateResourceException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId).chunks(List.of(diffSubsections)).build()));

        ChunkRegistrationItemDto diffParsed = sampleItem("chunk-1", "Original authoritative text.");
        diffParsed.setParsedConfidently(Boolean.FALSE);
        assertThrows(DuplicateResourceException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId).chunks(List.of(diffParsed)).build()));
    }

    @Test
    void shouldRejectMissingReleaseInvalidPageRangeAndUnlinkedProvisionVersion() {
        UUID unknownRelease = UUID.randomUUID();
        when(corpusReleaseRepository.findById(unknownRelease)).thenReturn(Optional.empty());
        assertThrows(ResourceNotFoundException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(unknownRelease)
                        .chunks(List.of(sampleItem("chunk-1", "Text")))
                        .build()));

        ChunkRegistrationItemDto badPages = sampleItem("chunk-1", "Text");
        badPages.setPageStart(10);
        badPages.setPageEnd(5);
        assertThrows(InvalidRequestException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of(badPages))
                        .build()));

        when(releaseProvisionRepository.existsByCorpusReleaseIdAndProvisionVersionId(releaseId, verId))
                .thenReturn(false);
        assertThrows(InvalidRequestException.class, () ->
                service.registerChunks(ChunkRegistrationRequest.builder()
                        .corpusReleaseId(releaseId)
                        .chunks(List.of(sampleItem("chunk-1", "Text")))
                        .build()));
        verify(legalChunkRepository, never()).save(any());
    }
}
