package com.jura.jura_backend.repository;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.entity.enums.DocumentType;
import com.jura.jura_backend.entity.enums.InstrumentType;
import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.entity.enums.VersionStatus;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.InvalidDataAccessApiUsageException;
import org.springframework.test.context.ActiveProfiles;

import java.time.LocalDate;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@ActiveProfiles("test")
class LegalChunkRepositoryTest {

    @Autowired
    private EntityManager entityManager;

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
    private LegalChunkRepository legalChunkRepository;

    private Instrument instrument;
    private SourceDocument sourceDocument;
    private Provision provision;
    private ProvisionVersion provisionVersion;
    private CorpusRelease corpusRelease;

    @BeforeEach
    void setUp() {
        instrument = instrumentRepository.save(Instrument.builder()
                .code("CPA_2019")
                .title("Consumer Protection Act, 2019")
                .shortTitle("CPA 2019")
                .instrumentType(InstrumentType.ACT)
                .jurisdiction("India")
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        sourceDocument = sourceDocumentRepository.save(SourceDocument.builder()
                .sourceCode("SRC-CPA-2019")
                .instrument(instrument)
                .documentTitle("The Consumer Protection Act, 2019")
                .documentType(DocumentType.STATUTE_PDF)
                .versionStatus(VersionStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        provision = provisionRepository.save(Provision.builder()
                .instrument(instrument)
                .provisionCode("SEC_34")
                .provisionLabel("Section 34")
                .heading("Jurisdiction of District Commission")
                .build());

        provisionVersion = provisionVersionRepository.save(ProvisionVersion.builder()
                .provision(provision)
                .instrument(instrument)
                .sourceDocument(sourceDocument)
                .versionNumber(1)
                .contentText("Subject to the other provisions of this Act, the District Commission shall have jurisdiction...")
                .validFrom(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        corpusRelease = corpusReleaseRepository.save(CorpusRelease.builder()
                .releaseTag("cpa-2026-01")
                .title("CPA Release 2026.01")
                .status(CorpusReleaseStatus.DRAFT)
                .createdBy("auditor@jura.law")
                .build());

        entityManager.flush();
    }

    @Test
    void shouldPersistAndLookupLegalChunkByChunkIdAndQdrantPointId() {
        UUID qdrantId = UUID.randomUUID();
        ArrayNode subsections = new ObjectMapper().createArrayNode().add("(1)").add("(a)");
        LegalChunk saved = legalChunkRepository.saveAndFlush(LegalChunk.builder()
                .chunkId("a".repeat(64))
                .qdrantPointId(qdrantId)
                .instrument(instrument)
                .provision(provision)
                .provisionVersion(provisionVersion)
                .sourceDocument(sourceDocument)
                .corpusRelease(corpusRelease)
                .unitType(LegalUnitType.SECTION)
                .chapter("Chapter IV")
                .sectionOrRule("Section 34")
                .heading("Jurisdiction of District Commission")
                .subsections(subsections)
                .pageStart(18)
                .pageEnd(18)
                .chunkIndex(0)
                .totalChunksInUnit(1)
                .chunkText("34. Jurisdiction of District Commission.—(1) Subject to the other provisions...")
                .parsedConfidently(Boolean.TRUE)
                .build());

        entityManager.clear();

        LegalChunk byChunkId = legalChunkRepository.findByChunkId("a".repeat(64)).orElseThrow();
        assertEquals(saved.getId(), byChunkId.getId());
        assertNotNull(byChunkId.getSubsections());
        assertTrue(byChunkId.getSubsections().toString().contains("(1)"));
        assertEquals("Section 34", byChunkId.getSectionOrRule());

        LegalChunk byQdrantId = legalChunkRepository.findByQdrantPointId(qdrantId).orElseThrow();
        assertEquals(saved.getId(), byQdrantId.getId());

        List<LegalChunk> batch = legalChunkRepository.findByChunkIdIn(List.of("a".repeat(64)));
        assertEquals(1, batch.size());
    }

    @Test
    void shouldRejectDuplicateChunkId() {
        legalChunkRepository.saveAndFlush(LegalChunk.builder()
                .chunkId("b".repeat(64))
                .qdrantPointId(UUID.randomUUID())
                .instrument(instrument)
                .provision(provision)
                .provisionVersion(provisionVersion)
                .sourceDocument(sourceDocument)
                .corpusRelease(corpusRelease)
                .unitType(LegalUnitType.SECTION)
                .sectionOrRule("Section 34")
                .pageStart(18)
                .pageEnd(18)
                .chunkIndex(0)
                .totalChunksInUnit(2)
                .chunkText("Part 1")
                .build());

        assertThrows(DataIntegrityViolationException.class, () ->
                legalChunkRepository.saveAndFlush(LegalChunk.builder()
                        .chunkId("b".repeat(64))
                        .qdrantPointId(UUID.randomUUID())
                        .instrument(instrument)
                        .provision(provision)
                        .provisionVersion(provisionVersion)
                        .sourceDocument(sourceDocument)
                        .corpusRelease(corpusRelease)
                        .unitType(LegalUnitType.SECTION)
                        .sectionOrRule("Section 34")
                        .pageStart(18)
                        .pageEnd(18)
                        .chunkIndex(1)
                        .totalChunksInUnit(2)
                        .chunkText("Part 2")
                        .build()));
    }

    @Test
    void shouldRejectInvalidPageRangeAndChunkIndexBounds() {
        InvalidDataAccessApiUsageException pageEx = assertThrows(
                InvalidDataAccessApiUsageException.class,
                () -> legalChunkRepository.saveAndFlush(LegalChunk.builder()
                        .chunkId("c".repeat(64))
                        .qdrantPointId(UUID.randomUUID())
                        .instrument(instrument)
                        .provision(provision)
                        .provisionVersion(provisionVersion)
                        .sourceDocument(sourceDocument)
                        .corpusRelease(corpusRelease)
                        .unitType(LegalUnitType.SECTION)
                        .sectionOrRule("Section 34")
                        .pageStart(10)
                        .pageEnd(5)
                        .chunkIndex(0)
                        .totalChunksInUnit(1)
                        .chunkText("Invalid page range")
                        .build())
        );
        assertInstanceOf(IllegalArgumentException.class, pageEx.getCause());
        assertTrue(pageEx.getCause().getMessage().contains("Invalid page range"));

        InvalidDataAccessApiUsageException indexEx = assertThrows(
                InvalidDataAccessApiUsageException.class,
                () -> legalChunkRepository.saveAndFlush(LegalChunk.builder()
                        .chunkId("d".repeat(64))
                        .qdrantPointId(UUID.randomUUID())
                        .instrument(instrument)
                        .provision(provision)
                        .provisionVersion(provisionVersion)
                        .sourceDocument(sourceDocument)
                        .corpusRelease(corpusRelease)
                        .unitType(LegalUnitType.SECTION)
                        .sectionOrRule("Section 34")
                        .pageStart(1)
                        .pageEnd(1)
                        .chunkIndex(1)
                        .totalChunksInUnit(1)
                        .chunkText("Invalid index")
                        .build())
        );
        assertInstanceOf(IllegalArgumentException.class, indexEx.getCause());
        assertTrue(indexEx.getCause().getMessage().contains("Invalid chunk index bounds"));
    }
}
