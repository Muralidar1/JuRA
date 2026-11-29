package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.ChunkRegistrationItemDto;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationRequest;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.ReleaseProvision;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.entity.enums.DocumentType;
import com.jura.jura_backend.entity.enums.InstrumentType;
import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.entity.enums.VersionStatus;
import com.jura.jura_backend.exception.DuplicateResourceException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.InstrumentRepository;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.ProvisionRepository;
import com.jura.jura_backend.repository.ProvisionVersionRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import com.jura.jura_backend.repository.SourceDocumentRepository;
import jakarta.persistence.EntityManagerFactory;
import org.hibernate.SessionFactory;
import org.hibernate.stat.Statistics;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Verifies Spring @Transactional rollback behavior against embedded H2 after a
 * SQL INSERT has actually been flushed under FlushModeType.AUTO.
 * Note: exercises H2 in-memory PostgreSQL-mode behavior, not live PostgreSQL.
 */
@Timeout(value = 60, unit = TimeUnit.SECONDS)
@SpringBootTest(properties = "spring.jpa.properties.hibernate.generate_statistics=true")
@ActiveProfiles("test")
class ChunkRegistrationTransactionTest {

    @Autowired private ChunkRegistrationService chunkRegistrationService;
    @Autowired private LegalChunkRepository legalChunkRepository;
    @Autowired private ReleaseProvisionRepository releaseProvisionRepository;
    @Autowired private CorpusReleaseRepository corpusReleaseRepository;
    @Autowired private ProvisionVersionRepository provisionVersionRepository;
    @Autowired private ProvisionRepository provisionRepository;
    @Autowired private SourceDocumentRepository sourceDocumentRepository;
    @Autowired private InstrumentRepository instrumentRepository;
    @Autowired private EntityManagerFactory entityManagerFactory;

    private Instrument instrument;
    private SourceDocument sourceDocument;
    private Provision provision;
    private ProvisionVersion provisionVersion;
    private CorpusRelease corpusRelease;
    private LegalChunk preExistingChunk;

    @BeforeEach
    void setUp() {
        instrument = instrumentRepository.save(Instrument.builder()
                .code("TX_ACT_" + UUID.randomUUID().toString().substring(0, 8))
                .title("Transaction Test Act")
                .instrumentType(InstrumentType.ACT)
                .jurisdiction("India")
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        sourceDocument = sourceDocumentRepository.save(SourceDocument.builder()
                .sourceCode("TX_DOC_" + UUID.randomUUID().toString().substring(0, 8))
                .instrument(instrument)
                .documentTitle("Transaction Test Gazette")
                .documentType(DocumentType.STATUTE_PDF)
                .versionStatus(VersionStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        provision = provisionRepository.save(Provision.builder()
                .instrument(instrument)
                .provisionCode("SEC_1")
                .provisionLabel("Section 1")
                .build());

        provisionVersion = provisionVersionRepository.save(ProvisionVersion.builder()
                .provision(provision)
                .instrument(instrument)
                .sourceDocument(sourceDocument)
                .versionNumber(1)
                .contentText("Section 1 authoritative text.")
                .validFrom(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        corpusRelease = corpusReleaseRepository.save(CorpusRelease.builder()
                .releaseTag("tx-rel-" + UUID.randomUUID().toString().substring(0, 8))
                .title("Transaction Test Release")
                .status(CorpusReleaseStatus.DRAFT)
                .createdBy("tx-test@jura.law")
                .build());

        releaseProvisionRepository.save(ReleaseProvision.builder()
                .id(UUID.randomUUID())
                .corpusRelease(corpusRelease)
                .provisionVersion(provisionVersion)
                .includedAt(Instant.now())
                .build());

        // Independently committed setup record before the tested registration transaction
        preExistingChunk = legalChunkRepository.saveAndFlush(LegalChunk.builder()
                .chunkId("tx-preexisting-" + UUID.randomUUID().toString().substring(0, 8))
                .qdrantPointId(UUID.randomUUID())
                .instrument(instrument)
                .provision(provision)
                .provisionVersion(provisionVersion)
                .sourceDocument(sourceDocument)
                .corpusRelease(corpusRelease)
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 1")
                .pageStart(1)
                .pageEnd(1)
                .chunkIndex(0)
                .totalChunksInUnit(2)
                .chunkText("Pre-existing committed authoritative chunk text.")
                .build());
    }

    @AfterEach
    void tearDown() {
        legalChunkRepository.deleteAll();
        releaseProvisionRepository.deleteAll();
        corpusReleaseRepository.deleteAll();
        provisionVersionRepository.deleteAll();
        provisionRepository.deleteAll();
        sourceDocumentRepository.deleteAll();
        instrumentRepository.deleteAll();
    }

    @Test
    void shouldRollBackFlushedFirstChunkInsertWhenSecondChunkConflictsWithCommittedRecord() {
        Statistics stats = entityManagerFactory.unwrap(SessionFactory.class).getStatistics();
        stats.setStatisticsEnabled(true);
        stats.clear();

        ChunkRegistrationItemDto validFirst = ChunkRegistrationItemDto.builder()
                .chunkId("tx-chunk-1-" + UUID.randomUUID().toString().substring(0, 8))
                .qdrantPointId(UUID.randomUUID())
                .instrumentId(instrument.getId())
                .provisionId(provision.getId())
                .provisionVersionId(provisionVersion.getId())
                .sourceDocumentId(sourceDocument.getId())
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 1")
                .pageStart(1)
                .pageEnd(1)
                .chunkIndex(1)
                .totalChunksInUnit(2)
                .chunkText("First valid chunk whose INSERT is flushed before second chunk fails.")
                .build();

        // Second item has valid bounds & relationships, but conflicts on preExistingChunk.chunkId
        // during findByChunkId(), which triggers Hibernate FlushModeType.AUTO flush of validFirst first.
        ChunkRegistrationItemDto conflictingSecond = ChunkRegistrationItemDto.builder()
                .chunkId(preExistingChunk.getChunkId())
                .qdrantPointId(preExistingChunk.getQdrantPointId())
                .instrumentId(instrument.getId())
                .provisionId(provision.getId())
                .provisionVersionId(provisionVersion.getId())
                .sourceDocumentId(sourceDocument.getId())
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 1")
                .pageStart(1)
                .pageEnd(1)
                .chunkIndex(0)
                .totalChunksInUnit(2)
                .chunkText("CONFLICTING TEXT FOR PRE-EXISTING CHUNK")
                .build();

        ChunkRegistrationRequest request = ChunkRegistrationRequest.builder()
                .corpusReleaseId(corpusRelease.getId())
                .chunks(List.of(validFirst, conflictingSecond))
                .build();

        assertThrows(DuplicateResourceException.class,
                () -> chunkRegistrationService.registerChunks(request));

        // Prove Hibernate actually executed an entity INSERT before the exception
        assertTrue(stats.getEntityInsertCount() >= 1,
                "Expected Hibernate to flush validFirst INSERT before DuplicateResourceException; insertCount="
                        + stats.getEntityInsertCount());

        // Prove validFirst was rolled back and preExistingChunk remained intact
        assertTrue(legalChunkRepository.findByChunkId(validFirst.getChunkId()).isEmpty());
        LegalChunk persistedSetup = legalChunkRepository.findByChunkId(preExistingChunk.getChunkId()).orElseThrow();
        assertEquals("Pre-existing committed authoritative chunk text.", persistedSetup.getChunkText());
        assertEquals(1, legalChunkRepository.count());
    }
}
