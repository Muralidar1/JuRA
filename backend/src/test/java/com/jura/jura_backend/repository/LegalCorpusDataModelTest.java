package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.DateRule;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.ReleaseProvision;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.entity.enums.DateRuleType;
import com.jura.jura_backend.entity.enums.DocumentType;
import com.jura.jura_backend.entity.enums.InstrumentType;
import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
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
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@DataJpaTest
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@ActiveProfiles("test")
class LegalCorpusDataModelTest {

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
    private ProvisionRelationRepository provisionRelationRepository;

    @Autowired
    private DateRuleRepository dateRuleRepository;

    @Autowired
    private CorpusReleaseRepository corpusReleaseRepository;

    @Autowired
    private ReleaseProvisionRepository releaseProvisionRepository;

    private Instrument cpa2019;
    private Instrument cpa1986;
    private SourceDocument cpa2019Source;
    private Provision sec34;
    private Provision sec11;

    @BeforeEach
    void setUp() {
        cpa1986 = instrumentRepository.saveAndFlush(Instrument.builder()
                .code("CPA_1986_TEST")
                .title("The Consumer Protection Act, 1986")
                .instrumentType(InstrumentType.ACT)
                .jurisdiction("INDIA_CENTRAL")
                .enactedDate(LocalDate.of(1986, 12, 24))
                .commencementDate(null) // Unknown date must remain null
                .repealDate(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.REPEALED)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        cpa2019 = instrumentRepository.saveAndFlush(Instrument.builder()
                .code("CPA_2019_TEST")
                .title("The Consumer Protection Act, 2019")
                .instrumentType(InstrumentType.ACT)
                .jurisdiction("INDIA_CENTRAL")
                .enactedDate(LocalDate.of(2019, 8, 9))
                .commencementDate(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        cpa2019Source = sourceDocumentRepository.saveAndFlush(SourceDocument.builder()
                .sourceCode("SRC-CPA-2019-TEST")
                .instrument(cpa2019)
                .documentTitle("The Consumer Protection Act, 2019")
                .documentType(DocumentType.STATUTE_PDF)
                .issuingAuthority("Ministry of Law and Justice")
                .officialSourceUrl("https://www.indiacode.nic.in/")
                .publicationDate(LocalDate.of(2019, 8, 9))
                .commencementDate(LocalDate.of(2020, 7, 20))
                .versionStatus(VersionStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        sec11 = provisionRepository.saveAndFlush(Provision.builder()
                .instrument(cpa1986)
                .provisionCode("SEC_11_1")
                .provisionLabel("Section 11(1)")
                .heading("Jurisdiction of District Forum")
                .build());

        sec34 = provisionRepository.saveAndFlush(Provision.builder()
                .instrument(cpa2019)
                .provisionCode("SEC_34_1")
                .provisionLabel("Section 34(1)")
                .heading("Jurisdiction of District Commission")
                .build());
    }

    @Test
    void shouldPersistEntityRelationshipsAndExplicitDates() {
        ProvisionVersion v1 = provisionVersionRepository.saveAndFlush(ProvisionVersion.builder()
                .provision(sec34)
                .instrument(cpa2019)
                .sourceDocument(cpa2019Source)
                .versionNumber(1)
                .contentText("District Commission jurisdiction up to one crore rupees.")
                .validFrom(LocalDate.of(2020, 7, 20))
                .validTo(LocalDate.of(2021, 12, 30))
                .legalStatus(LegalStatus.HISTORICAL)
                .sourceLocation("CPA 2019, Section 34(1)")
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        ProvisionRelation relation = provisionRelationRepository.saveAndFlush(ProvisionRelation.builder()
                .sourceProvision(sec34)
                .targetProvision(sec11)
                .sourceVersion(v1)
                .relationType(ProvisionRelationType.REPLACES)
                .notes("CPA 2019 s.34 replaces CPA 1986 s.11")
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        DateRule dateRule = dateRuleRepository.saveAndFlush(DateRule.builder()
                .instrument(cpa2019)
                .provisionVersion(v1)
                .sourceDocument(cpa2019Source)
                .ruleType(DateRuleType.COMMENCEMENT)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .publicationDate(LocalDate.of(2019, 8, 9))
                .description("Commenced via S.O. 2351(E)")
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        assertNotNull(relation.getId());
        assertEquals(LocalDate.of(2019, 8, 9), dateRule.getPublicationDate());
        assertEquals(LocalDate.of(2020, 7, 20), dateRule.getEffectiveDate());
        assertEquals(1, provisionRelationRepository.findBySourceProvisionId(sec34.getId()).size());
    }

    @Test
    void shouldPreserveUnknownDatesAsNullWithoutFabrication() {
        ProvisionVersion historicalVersion = provisionVersionRepository.saveAndFlush(ProvisionVersion.builder()
                .provision(sec11)
                .instrument(cpa1986)
                .sourceDocument(cpa2019Source)
                .versionNumber(1)
                .contentText("District Forum jurisdiction up to twenty lakh rupees.")
                .validFrom(null)
                .validTo(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.REPEALED)
                .sourceLocation("CPA 1986, Section 11(1)")
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        Instrument reloadedInstrument = instrumentRepository.findById(cpa1986.getId()).orElseThrow();
        ProvisionVersion reloadedVersion = provisionVersionRepository.findById(historicalVersion.getId()).orElseThrow();

        assertNull(reloadedInstrument.getCommencementDate());
        assertNull(reloadedVersion.getValidFrom());
        assertEquals(LocalDate.of(2020, 7, 20), reloadedVersion.getValidTo());
    }

    @Test
    void shouldRejectInvalidHalfOpenIntervalWhereValidFromIsNotBeforeValidTo() {
        LocalDate sameDate = LocalDate.of(2020, 7, 20);
        ProvisionVersion invalidVersion = ProvisionVersion.builder()
                .provision(sec34)
                .instrument(cpa2019)
                .sourceDocument(cpa2019Source)
                .versionNumber(1)
                .contentText("Invalid empty half-open interval.")
                .validFrom(sameDate)
                .validTo(sameDate)
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        InvalidDataAccessApiUsageException ex = assertThrows(
                InvalidDataAccessApiUsageException.class,
                () -> provisionVersionRepository.saveAndFlush(invalidVersion)
        );
        assertInstanceOf(IllegalArgumentException.class, ex.getCause());
    }

    @Test
    void shouldEnforceProvisionVersionUniquenessPerProvisionAndVersionNumber() {
        provisionVersionRepository.saveAndFlush(ProvisionVersion.builder()
                .provision(sec34)
                .instrument(cpa2019)
                .sourceDocument(cpa2019Source)
                .versionNumber(1)
                .contentText("Version 1 text.")
                .validFrom(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        ProvisionVersion duplicate = ProvisionVersion.builder()
                .provision(sec34)
                .instrument(cpa2019)
                .sourceDocument(cpa2019Source)
                .versionNumber(1)
                .contentText("Duplicate version 1 text.")
                .validFrom(LocalDate.of(2021, 1, 1))
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        assertThrows(DataIntegrityViolationException.class, () -> provisionVersionRepository.saveAndFlush(duplicate));
    }

    @Test
    void shouldEnforceUniqueProvisionCodeWithinInstrument() {
        Provision duplicate = Provision.builder()
                .instrument(cpa2019)
                .provisionCode("SEC_34_1")
                .provisionLabel("Section 34(1) Duplicate")
                .build();

        assertThrows(DataIntegrityViolationException.class, () -> provisionRepository.saveAndFlush(duplicate));
    }

    @Test
    void shouldRejectSelfReferentialProvisionRelation() {
        ProvisionRelation selfLoop = ProvisionRelation.builder()
                .sourceProvision(sec34)
                .targetProvision(sec34)
                .relationType(ProvisionRelationType.RELATED_TO)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        InvalidDataAccessApiUsageException ex = assertThrows(
                InvalidDataAccessApiUsageException.class,
                () -> provisionRelationRepository.saveAndFlush(selfLoop)
        );
        assertInstanceOf(IllegalArgumentException.class, ex.getCause());
    }

    @Test
    void shouldCreateCorpusReleaseAndPreventModificationAfterPublish() {
        ProvisionVersion v1 = provisionVersionRepository.saveAndFlush(ProvisionVersion.builder()
                .provision(sec34)
                .instrument(cpa2019)
                .sourceDocument(cpa2019Source)
                .versionNumber(1)
                .contentText("Version 1 text.")
                .validFrom(LocalDate.of(2020, 7, 20))
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build());

        CorpusRelease release = corpusReleaseRepository.saveAndFlush(CorpusRelease.builder()
                .releaseTag("cpa-test-v1.0.0")
                .title("Test Corpus Release")
                .status(CorpusReleaseStatus.DRAFT)
                .createdBy("reviewer@jura.law")
                .build());

        releaseProvisionRepository.saveAndFlush(ReleaseProvision.builder()
                .corpusRelease(release)
                .provisionVersion(v1)
                .build());

        release.setStatus(CorpusReleaseStatus.PUBLISHED);
        corpusReleaseRepository.saveAndFlush(release);
        entityManager.clear();

        CorpusRelease published = corpusReleaseRepository.findByReleaseTag("cpa-test-v1.0.0").orElseThrow();
        assertEquals(CorpusReleaseStatus.PUBLISHED, published.getStatus());
        assertNotNull(published.getPublishedAt());

        List<ReleaseProvision> links = releaseProvisionRepository.findByCorpusReleaseId(published.getId());
        assertEquals(1, links.size());

        published.setTitle("Silently Altered Title");
        InvalidDataAccessApiUsageException ex = assertThrows(
                InvalidDataAccessApiUsageException.class,
                () -> corpusReleaseRepository.saveAndFlush(published)
        );
        assertInstanceOf(IllegalStateException.class, ex.getCause());
    }
}
