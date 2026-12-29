package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.rag.CitationDto;
import com.jura.jura_backend.dto.rag.QuotationReferenceDto;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.InstrumentType;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.exception.PythonServiceException;
import com.jura.jura_backend.repository.LegalChunkRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class GroundingValidationServiceTest {

    @Mock
    private LegalChunkRepository legalChunkRepository;

    @InjectMocks
    private GroundingValidationService service;

    private LegalChunk buildDbChunk(UUID relId, UUID verId, UUID instId, UUID provId, SourceDocument doc, String cid, String text) {
        return LegalChunk.builder()
                .id(UUID.randomUUID())
                .chunkId(cid)
                .corpusRelease(CorpusRelease.builder().id(relId).build())
                .instrument(Instrument.builder().id(instId).title("Consumer Protection Act, 2019").instrumentType(InstrumentType.ACT).build())
                .provision(Provision.builder().id(provId).heading("Jurisdiction of District Commission").build())
                .provisionVersion(ProvisionVersion.builder().id(verId).versionNumber(1).build())
                .sourceDocument(doc)
                .sectionOrRule("34")
                .heading("Jurisdiction of District Commission")
                .pageStart(12)
                .pageEnd(13)
                .chunkText(text)
                .build();
    }

    @Test
    void resolvesAuthoritativeCitationsFromPostgresAndIgnoresLlmMetadata() {
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        UUID instId = UUID.randomUUID();
        UUID provId = UUID.randomUUID();
        SourceDocument doc = SourceDocument.builder()
                .id(UUID.randomUUID())
                .documentTitle("CPA 2019 Gazette PDF")
                .officialSourceUrl("https://egazette.gov.in/cpa2019.pdf")
                .build();
        LegalChunk dbChunk = buildDbChunk(relId, verId, instId, provId, doc, "cpa-s34", "District Commission shall have jurisdiction up to fifty lakh rupees.");

        when(legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(relId, List.of("cpa-s34"))).thenReturn(List.of(dbChunk));

        RagResponseDto res = RagResponseDto.builder()
                .query("Section 34 jurisdiction")
                .status("ANSWERED")
                .answerSummary("Up to fifty lakh rupees.")
                .claims(List.of(RagClaimDto.builder()
                        .claimId("claim-1")
                        .statement("District Commission has jurisdiction up to fifty lakh rupees.")
                        .evidenceIds(List.of("cpa-s34"))
                        .confidence(0.95)
                        .citationReferences(List.of(CitationDto.builder()
                                .evidenceId("cpa-s34")
                                .instrumentName("Fake LLM Act")
                                .officialSourceUrl("https://fake-llm.example.com")
                                .pageStart(999)
                                .build()))
                        .quotationReferences(List.of(QuotationReferenceDto.builder()
                                .evidenceId("cpa-s34")
                                .quotedText("jurisdiction up to fifty lakh rupees")
                                .build()))
                        .build()))
                .evidence(List.of(RagEvidenceDto.builder()
                        .chunkId("cpa-s34")
                        .corpusReleaseId(relId.toString())
                        .provisionVersionId(verId.toString())
                        .instrumentId(instId.toString())
                        .provisionId(provId.toString())
                        .sectionNumber("999-LLM")
                        .pageStart(999)
                        .text("District Commission shall have jurisdiction up to fifty lakh rupees.")
                        .textResolved(true)
                        .build()))
                .build();

        QueryStatus status = service.validateAndEnrich(relId, List.of(verId), res);

        assertThat(status).isEqualTo(QueryStatus.ANSWERED);
        assertThat(res.getCitations()).hasSize(1);
        CitationDto cit = res.getCitations().get(0);
        assertThat(cit.getInstrumentName()).isEqualTo("Consumer Protection Act, 2019");
        assertThat(cit.getSectionNumber()).isEqualTo("34");
        assertThat(cit.getPageStart()).isEqualTo(12);
        assertThat(cit.getOfficialSourceUrl()).isEqualTo("https://egazette.gov.in/cpa2019.pdf");
        assertThat(res.getClaims().get(0).getValidationStatus()).isEqualTo("VALIDATED");
        assertThat(res.getClaims().get(0).getQuotationReferences().get(0).getQuotationValidationStatus()).isEqualTo("VALID");
    }

    @Test
    void handlesMissingSourceDocumentAndMissingPagesSafely() {
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        LegalChunk dbChunk = LegalChunk.builder()
                .id(UUID.randomUUID())
                .chunkId("cpa-nodoc")
                .corpusRelease(CorpusRelease.builder().id(relId).build())
                .provisionVersion(ProvisionVersion.builder().id(verId).versionNumber(2).build())
                .sectionOrRule("4")
                .chunkText("Rule 4 fee schedule.")
                .build();

        when(legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(relId, List.of("cpa-nodoc"))).thenReturn(List.of(dbChunk));

        RagResponseDto res = RagResponseDto.builder()
                .status("ANSWERED")
                .claims(List.of(RagClaimDto.builder().statement("Fee schedule").evidenceIds(List.of("cpa-nodoc")).build()))
                .evidence(List.of(RagEvidenceDto.builder().chunkId("cpa-nodoc").corpusReleaseId(relId.toString()).provisionVersionId(verId.toString()).text("Rule 4 fee schedule.").textResolved(true).build()))
                .build();

        QueryStatus status = service.validateAndEnrich(relId, List.of(verId), res);
        assertThat(status).isEqualTo(QueryStatus.ANSWERED);
        CitationDto cit = res.getCitations().get(0);
        assertThat(cit.getSourceDocumentTitle()).isNull();
        assertThat(cit.getOfficialSourceUrl()).isNull();
        assertThat(cit.getPageStart()).isNull();
        assertThat(cit.getPageEnd()).isNull();
    }

    @Test
    void rejectsCrossQueryUnknownEvidenceInvalidQuotationAndEnforcesStatusPrecedence() {
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        LegalChunk dbChunk = buildDbChunk(relId, verId, UUID.randomUUID(), UUID.randomUUID(), null, "cpa-s34", "District Commission shall have jurisdiction up to fifty lakh rupees.");

        when(legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(relId, List.of("cpa-s34"))).thenReturn(List.of(dbChunk));

        RagResponseDto res = RagResponseDto.builder()
                .status("ANSWERED")
                .claims(List.of(
                        RagClaimDto.builder()
                                .statement("Claim with fabricated quote")
                                .evidenceIds(List.of("cpa-s34"))
                                .confidence(0.99)
                                .quotationReferences(List.of(QuotationReferenceDto.builder()
                                        .evidenceId("cpa-s34")
                                        .quotedText("one crore rupees")
                                        .build()))
                                .build(),
                        RagClaimDto.builder()
                                .statement("Claim with cross-query evidence")
                                .evidenceIds(List.of("other-query-chunk"))
                                .build()
                ))
                .evidence(List.of(RagEvidenceDto.builder()
                        .chunkId("cpa-s34")
                        .corpusReleaseId(relId.toString())
                        .provisionVersionId(verId.toString())
                        .text("District Commission shall have jurisdiction up to fifty lakh rupees.")
                        .textResolved(true)
                        .build()))
                .build();

        QueryStatus status = service.validateAndEnrich(relId, List.of(verId), res);
        // Zero validated claims -> cannot be ANSWERED
        assertThat(status).isEqualTo(QueryStatus.INSUFFICIENT_EVIDENCE);
        assertThat(res.getClaims().get(0).getValidationStatus()).isEqualTo("INVALID_QUOTATION");
        assertThat(res.getClaims().get(1).getValidationStatus()).isEqualTo("INVALID_EVIDENCE_REFERENCE");
        assertThat(res.getValidationSummary().getInvalidQuotations()).isEqualTo(1);
        assertThat(res.getValidationSummary().getRejectedEvidenceIds()).contains("other-query-chunk");
    }

    @Test
    void rejectsWrongReleaseIneligibleVersionAndDisablesAnswerWithheld() {
        UUID relId = UUID.randomUUID();
        UUID wrongRel = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        UUID ineligVer = UUID.randomUUID();

        assertThatThrownBy(() -> service.validateAndEnrich(relId, List.of(verId), RagResponseDto.builder()
                .evidence(List.of(RagEvidenceDto.builder().chunkId("c1").corpusReleaseId(wrongRel.toString()).provisionVersionId(verId.toString()).build()))
                .build()))
                .isInstanceOf(PythonServiceException.class);

        assertThatThrownBy(() -> service.validateAndEnrich(relId, List.of(verId), RagResponseDto.builder()
                .evidence(List.of(RagEvidenceDto.builder().chunkId("c1").corpusReleaseId(relId.toString()).provisionVersionId(ineligVer.toString()).build()))
                .build()))
                .isInstanceOf(PythonServiceException.class);

        RagResponseDto withheld = RagResponseDto.builder().status("ANSWER_WITHHELD").build();
        QueryStatus status = service.validateAndEnrich(relId, List.of(verId), withheld);
        assertThat(status).isEqualTo(QueryStatus.INSUFFICIENT_EVIDENCE);
        assertThat(withheld.getValidationSummary().isAnswerWithheldPolicyEnabled()).isFalse();
    }

    @Test
    void failsClosedWhenDbChunkMissingOrQueryIdMismatchedOrChunkUnretrieved() {
        UUID qA = UUID.randomUUID();
        UUID qB = UUID.randomUUID();
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();

        // 1. Cross-query queryId mismatch -> 502
        assertThatThrownBy(() -> service.validateAndEnrich(qA, relId, List.of(verId),
                RagResponseDto.builder().queryId(qB).build()))
                .isInstanceOf(PythonServiceException.class);

        // 2. Missing DB chunk record -> fails closed (never falls back to RagEvidenceDto)
        when(legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(relId, List.of("missing-db-chunk")))
                .thenReturn(List.of());
        RagResponseDto missingDbRes = RagResponseDto.builder()
                .queryId(qA)
                .status("ANSWERED")
                .claims(List.of(RagClaimDto.builder().statement("Claim").evidenceIds(List.of("missing-db-chunk")).build()))
                .evidence(List.of(RagEvidenceDto.builder().chunkId("missing-db-chunk").corpusReleaseId(relId.toString()).provisionVersionId(verId.toString()).text("Some text").textResolved(true).build()))
                .build();
        QueryStatus status = service.validateAndEnrich(qA, relId, List.of(verId), missingDbRes);
        assertThat(status).isEqualTo(QueryStatus.INSUFFICIENT_EVIDENCE);
        assertThat(missingDbRes.getClaims().get(0).getValidationStatus()).isEqualTo("INVALID_EVIDENCE_REFERENCE");
        assertThat(missingDbRes.getCitations()).isEmpty();
    }
}
