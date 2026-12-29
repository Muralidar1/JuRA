package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.rag.CitationDto;
import com.jura.jura_backend.dto.rag.QuotationReferenceDto;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.dto.rag.RagUncertaintyDto;
import com.jura.jura_backend.dto.rag.ValidationSummaryDto;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.exception.PythonServiceException;
import com.jura.jura_backend.repository.LegalChunkRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

/**
 * Phase 9 authoritative Java grounding validator:
 * - Independently validates Python evidence IDs against selected corpus release,
 *   eligible provision versions, and authoritative PostgreSQL LegalChunk records.
 * - Resolves citations strictly from PostgreSQL entities (never LLM output).
 * - Re-validates exact quotations against authoritative chunk text.
 * - Enforces deterministic answer status precedence (zero validated claims != ANSWERED;
 *   ANSWER_WITHHELD remains disabled without an approved policy).
 */
@Service
@RequiredArgsConstructor
public class GroundingValidationService {

    private static final String DEFAULT_DISCLAIMER =
            "This is a legal research summary grounded in retrieved materials and does not "
                    + "constitute legal advice.";

    private final LegalChunkRepository legalChunkRepository;

    @Transactional(readOnly = true)
    public QueryStatus validateAndEnrich(
            UUID expectedReleaseId,
            List<UUID> eligibleVersionIds,
            RagResponseDto ragResponse
    ) {
        return validateAndEnrich(null, expectedReleaseId, eligibleVersionIds, ragResponse);
    }

    @Transactional(readOnly = true)
    public QueryStatus validateAndEnrich(
            UUID expectedQueryId,
            UUID expectedReleaseId,
            List<UUID> eligibleVersionIds,
            RagResponseDto ragResponse
    ) {
        if (eligibleVersionIds == null) {
            throw new PythonServiceException(
                    "Eligible provision version list is missing; refusing unrestricted validation",
                    HttpStatus.BAD_GATEWAY
            );
        }

        if (expectedQueryId != null && ragResponse.getQueryId() != null
                && !expectedQueryId.equals(ragResponse.getQueryId())) {
            throw new PythonServiceException(
                    "Python returned response for a different queryId",
                    HttpStatus.BAD_GATEWAY
            );
        }

        if (ragResponse.getRetrievalMetadata() != null
                && ragResponse.getRetrievalMetadata().getCorpusReleaseId() != null
                && !expectedReleaseId.toString().equals(ragResponse.getRetrievalMetadata().getCorpusReleaseId())) {
            throw new PythonServiceException(
                    "Python returned evidence from an unauthorized corpus release",
                    HttpStatus.BAD_GATEWAY
            );
        }

        List<RagEvidenceDto> evidenceList = ragResponse.getEvidence() != null ? ragResponse.getEvidence() : List.of();
        Set<String> allowedVersionSet = eligibleVersionIds.stream().map(UUID::toString).collect(Collectors.toSet());

        if (!evidenceList.isEmpty() && eligibleVersionIds.isEmpty()) {
            throw new PythonServiceException(
                    "Python returned evidence when zero provision versions were eligible",
                    HttpStatus.BAD_GATEWAY
            );
        }

        for (RagEvidenceDto ev : evidenceList) {
            if (ev.getCorpusReleaseId() == null || !expectedReleaseId.toString().equals(ev.getCorpusReleaseId())) {
                throw new PythonServiceException(
                        "Python returned evidence from an unauthorized corpus release",
                        HttpStatus.BAD_GATEWAY
                );
            }
            if (ev.getProvisionVersionId() == null || !allowedVersionSet.contains(ev.getProvisionVersionId())) {
                throw new PythonServiceException(
                        "Python returned evidence outside Java-approved provision versions",
                        HttpStatus.BAD_GATEWAY
                );
            }
        }

        // Current-query retrieval allowlist from metadata/trace (when supplied)
        Set<String> queryContextAllowlist = null;
        if (ragResponse.getRetrievalMetadata() != null
                && ragResponse.getRetrievalMetadata().getContextChunkIds() != null
                && !ragResponse.getRetrievalMetadata().getContextChunkIds().isEmpty()) {
            queryContextAllowlist = new LinkedHashSet<>(ragResponse.getRetrievalMetadata().getContextChunkIds());
        }

        // Fail-closed PostgreSQL chunk lookup (no conditional bypass when DB chunks are absent)
        Map<String, LegalChunk> dbChunksByCid = new LinkedHashMap<>();
        if (!evidenceList.isEmpty()) {
            List<String> cids = evidenceList.stream()
                    .map(RagEvidenceDto::getChunkId)
                    .filter(id -> id != null && !id.isBlank())
                    .distinct()
                    .toList();
            if (!cids.isEmpty()) {
                for (LegalChunk chunk : legalChunkRepository.findByCorpusReleaseIdAndChunkIdIn(expectedReleaseId, cids)) {
                    dbChunksByCid.put(chunk.getChunkId(), chunk);
                }
            }
        }

        Map<String, RagEvidenceDto> validEvidenceById = new LinkedHashMap<>();
        Map<String, String> authoritativeTextById = new LinkedHashMap<>();
        Set<String> rejectedEvidenceIds = new LinkedHashSet<>();
        if (ragResponse.getUncertainty() != null && ragResponse.getUncertainty().getRejectedEvidenceIds() != null) {
            rejectedEvidenceIds.addAll(ragResponse.getUncertainty().getRejectedEvidenceIds());
        }

        for (RagEvidenceDto ev : evidenceList) {
            String cid = ev.getChunkId();
            if (cid == null || cid.isBlank()) {
                continue;
            }
            if (queryContextAllowlist != null && !queryContextAllowlist.contains(cid)) {
                rejectedEvidenceIds.add(cid);
                continue;
            }
            LegalChunk dbChunk = dbChunksByCid.get(cid);
            if (dbChunk == null || !isDbChunkValid(dbChunk, ev, expectedReleaseId, allowedVersionSet)) {
                rejectedEvidenceIds.add(cid);
                continue;
            }
            validEvidenceById.put(cid, ev);
            authoritativeTextById.put(cid, dbChunk.getChunkText());
        }

        // Resolve authoritative citations exclusively from PostgreSQL
        Map<String, CitationDto> citationsByEid = new LinkedHashMap<>();
        for (String cid : validEvidenceById.keySet()) {
            LegalChunk dbChunk = dbChunksByCid.get(cid);
            if (dbChunk != null) {
                citationsByEid.put(cid, resolveCitationFromDb(dbChunk, expectedReleaseId));
            }
        }

        List<RagClaimDto> claims = ragResponse.getClaims() != null ? ragResponse.getClaims() : List.of();
        int validatedClaims = 0;
        int partialClaims = 0;
        int unsupportedClaims = 0;
        int invalidRefClaims = 0;
        int invalidQuoteClaims = 0;
        int contradictedClaims = 0;
        int reviewClaims = 0;
        int totalQuotes = 0;
        int validQuotes = 0;
        int invalidQuotes = 0;
        List<String> notes = new ArrayList<>();
        if (ragResponse.getUncertainty() != null && ragResponse.getUncertainty().getNotes() != null) {
            notes.addAll(ragResponse.getUncertainty().getNotes());
        }

        for (int i = 0; i < claims.size(); i++) {
            RagClaimDto claim = claims.get(i);
            if (claim.getClaimId() == null || claim.getClaimId().isBlank()) {
                claim.setClaimId("claim-" + (i + 1));
            }
            List<String> reasons = claim.getValidationReasons() != null
                    ? new ArrayList<>(claim.getValidationReasons())
                    : new ArrayList<>();
            List<String> verifiedIds = new ArrayList<>();
            List<String> unverifiedIds = claim.getUnverifiedEvidenceIds() != null
                    ? new ArrayList<>(claim.getUnverifiedEvidenceIds())
                    : new ArrayList<>();

            if (claim.getEvidenceIds() != null) {
                for (String eid : claim.getEvidenceIds()) {
                    if (validEvidenceById.containsKey(eid)) {
                        if (!verifiedIds.contains(eid)) {
                            verifiedIds.add(eid);
                        }
                    } else {
                        if (!unverifiedIds.contains(eid)) {
                            unverifiedIds.add(eid);
                        }
                        rejectedEvidenceIds.add(eid);
                        reasons.add("Java validation rejected evidence_id '" + eid + "'.");
                    }
                }
            }
            claim.setEvidenceIds(verifiedIds);
            claim.setUnverifiedEvidenceIds(unverifiedIds);

            // Authoritative citations for this claim's verified evidence IDs
            List<CitationDto> claimCitations = new ArrayList<>();
            for (String eid : verifiedIds) {
                CitationDto cit = citationsByEid.get(eid);
                if (cit != null) {
                    claimCitations.add(cit);
                }
            }
            claim.setCitationReferences(claimCitations);

            // Independently validate quotations against authoritative text
            boolean hasInvalidQuote = false;
            if (claim.getQuotationReferences() != null) {
                for (QuotationReferenceDto q : claim.getQuotationReferences()) {
                    totalQuotes++;
                    validateQuotation(q, authoritativeTextById);
                    if ("VALID".equals(q.getQuotationValidationStatus())) {
                        validQuotes++;
                    } else {
                        invalidQuotes++;
                        hasInvalidQuote = true;
                        if (q.getValidationReason() != null) {
                            reasons.add(q.getValidationReason());
                        }
                    }
                }
            }

            String currentStatus = claim.getValidationStatus();
            if ("CONTRADICTED".equals(currentStatus)) {
                contradictedClaims++;
            } else if (hasInvalidQuote || "INVALID_QUOTATION".equals(currentStatus)) {
                claim.setValidationStatus("INVALID_QUOTATION");
                invalidQuoteClaims++;
            } else if (verifiedIds.isEmpty() && !unverifiedIds.isEmpty()) {
                claim.setValidationStatus("INVALID_EVIDENCE_REFERENCE");
                invalidRefClaims++;
            } else if (verifiedIds.isEmpty()) {
                claim.setValidationStatus("UNSUPPORTED");
                unsupportedClaims++;
            } else if (!unverifiedIds.isEmpty() || "PARTIALLY_SUPPORTED".equals(currentStatus)) {
                claim.setValidationStatus("PARTIALLY_SUPPORTED");
                partialClaims++;
            } else if ("REQUIRES_REVIEW".equals(currentStatus)) {
                reviewClaims++;
            } else {
                claim.setValidationStatus("VALIDATED");
                validatedClaims++;
            }
            claim.setValidationReasons(reasons);
        }

        ragResponse.setCitations(new ArrayList<>(citationsByEid.values()));
        if (ragResponse.getDisclaimer() == null || ragResponse.getDisclaimer().isBlank()) {
            ragResponse.setDisclaimer(DEFAULT_DISCLAIMER);
        }

        RagUncertaintyDto uncertainty = ragResponse.getUncertainty();
        if (uncertainty == null) {
            uncertainty = new RagUncertaintyDto();
            ragResponse.setUncertainty(uncertainty);
        }
        uncertainty.setRejectedEvidenceIds(new ArrayList<>(rejectedEvidenceIds));

        QueryStatus terminalStatus = resolveFinalStatus(
                ragResponse.getStatus(),
                validatedClaims,
                partialClaims,
                unsupportedClaims,
                invalidRefClaims,
                invalidQuoteClaims,
                reviewClaims,
                rejectedEvidenceIds,
                notes
        );
        ragResponse.setStatus(terminalStatus.name());

        List<String> missingProvs = ragResponse.getValidationSummary() != null
                && ragResponse.getValidationSummary().getMissingRequiredProvisions() != null
                ? ragResponse.getValidationSummary().getMissingRequiredProvisions()
                : List.of();

        ragResponse.setValidationSummary(ValidationSummaryDto.builder()
                .totalClaims(claims.size())
                .validatedClaims(validatedClaims)
                .partiallySupportedClaims(partialClaims)
                .unsupportedClaims(unsupportedClaims)
                .invalidReferenceClaims(invalidRefClaims)
                .invalidQuotationClaims(invalidQuoteClaims)
                .contradictedClaims(contradictedClaims)
                .requiresReviewClaims(reviewClaims)
                .totalQuotations(totalQuotes)
                .validQuotations(validQuotes)
                .invalidQuotations(invalidQuotes)
                .rejectedEvidenceIds(new ArrayList<>(rejectedEvidenceIds))
                .missingRequiredProvisions(missingProvs)
                .answerWithheldPolicyEnabled(false)
                .supportAssessmentMethod("java_deterministic_db_validation_plus_python_layer_b")
                .notes(notes)
                .build());

        return terminalStatus;
    }

    private boolean isDbChunkValid(
            LegalChunk dbChunk,
            RagEvidenceDto ev,
            UUID expectedReleaseId,
            Set<String> allowedVersionSet
    ) {
        if (dbChunk.getCorpusRelease() == null || !expectedReleaseId.equals(dbChunk.getCorpusRelease().getId())) {
            return false;
        }
        if (dbChunk.getProvisionVersion() == null || !allowedVersionSet.contains(dbChunk.getProvisionVersion().getId().toString())) {
            return false;
        }
        if (dbChunk.getChunkText() == null || dbChunk.getChunkText().isBlank()) {
            return false;
        }
        if (ev.getProvisionId() != null && dbChunk.getProvision() != null
                && !ev.getProvisionId().equals(dbChunk.getProvision().getId().toString())) {
            return false;
        }
        if (ev.getInstrumentId() != null && dbChunk.getInstrument() != null
                && !ev.getInstrumentId().equals(dbChunk.getInstrument().getId().toString())) {
            return false;
        }
        return true;
    }

    private CitationDto resolveCitationFromDb(LegalChunk chunk, UUID corpusReleaseId) {
        Instrument inst = chunk.getInstrument();
        Provision prov = chunk.getProvision();
        ProvisionVersion ver = chunk.getProvisionVersion();
        SourceDocument doc = chunk.getSourceDocument();
        return CitationDto.builder()
                .evidenceId(chunk.getChunkId())
                .instrumentName(inst != null ? inst.getTitle() : null)
                .instrumentType(inst != null && inst.getInstrumentType() != null ? inst.getInstrumentType().name() : null)
                .sectionNumber(chunk.getSectionOrRule())
                .provisionTitle(chunk.getHeading() != null ? chunk.getHeading() : (prov != null ? prov.getHeading() : null))
                .provisionVersionId(ver != null ? ver.getId().toString() : null)
                .provisionVersionNumber(ver != null ? ver.getVersionNumber() : null)
                .documentId(doc != null ? doc.getId().toString() : null)
                .sourceDocumentTitle(doc != null ? doc.getDocumentTitle() : null)
                .pageStart(chunk.getPageStart())
                .pageEnd(chunk.getPageEnd())
                .officialSourceUrl(doc != null ? doc.getOfficialSourceUrl() : null)
                .corpusReleaseId(corpusReleaseId.toString())
                .build();
    }

    private CitationDto resolveCitationFromEvidenceDto(RagEvidenceDto ev, UUID corpusReleaseId) {
        return CitationDto.builder()
                .evidenceId(ev.getChunkId())
                .sectionNumber(ev.getSectionNumber())
                .provisionTitle(ev.getHeading())
                .provisionVersionId(ev.getProvisionVersionId())
                .documentId(ev.getDocumentId())
                .pageStart(ev.getPageStart())
                .pageEnd(ev.getPageEnd())
                .corpusReleaseId(corpusReleaseId.toString())
                .build();
    }

    private void validateQuotation(QuotationReferenceDto q, Map<String, String> authoritativeTextById) {
        String eid = q.getEvidenceId();
        String text = eid != null ? authoritativeTextById.get(eid) : null;
        if (text == null) {
            q.setQuotationValidationStatus("INVALID_EVIDENCE_REFERENCE");
            q.setValidationReason("Quotation references unknown or ineligible evidence_id '" + eid + "'.");
            return;
        }
        String quote = q.getQuotedText();
        if (quote == null || quote.isEmpty()) {
            q.setQuotationValidationStatus("INVALID_QUOTATION");
            q.setValidationReason("Quoted text is empty.");
            return;
        }
        if (q.getStartOffset() != null || q.getEndOffset() != null) {
            Integer start = q.getStartOffset();
            Integer end = q.getEndOffset();
            if (start == null || end == null || start < 0 || end <= start || end > text.length()
                    || !text.substring(start, end).equals(quote)) {
                q.setQuotationValidationStatus("OFFSET_MISMATCH");
                q.setValidationReason("Supplied offsets do not match exact substring in authoritative PostgreSQL chunk text.");
                return;
            }
        } else if (!text.contains(quote)) {
            q.setQuotationValidationStatus("INVALID_QUOTATION");
            q.setValidationReason("Quoted text is not an exact substring of authoritative PostgreSQL chunk text.");
            return;
        }
        q.setQuotationValidationStatus("VALID");
        q.setValidationReason("Exact substring verified against authoritative PostgreSQL chunk text.");
    }

    private QueryStatus resolveFinalStatus(
            String rawStatus,
            int validatedClaims,
            int partialClaims,
            int unsupportedClaims,
            int invalidRefClaims,
            int invalidQuoteClaims,
            int reviewClaims,
            Set<String> rejectedEvidenceIds,
            List<String> notes
    ) {
        String norm = rawStatus != null ? rawStatus.trim().toUpperCase() : "FAILED";
        if ("ANSWER_WITHHELD".equals(norm)) {
            notes.add("ANSWER_WITHHELD policy is disabled; downgrading status based on validated claims.");
            return validatedClaims > 0 ? QueryStatus.PARTIAL : QueryStatus.INSUFFICIENT_EVIDENCE;
        }
        return switch (norm) {
            case "NEEDS_FACTS" -> QueryStatus.NEEDS_FACTS;
            case "CONFLICT" -> QueryStatus.CONFLICT;
            case "OUT_OF_SCOPE" -> QueryStatus.OUT_OF_SCOPE;
            case "INSUFFICIENT_EVIDENCE" -> QueryStatus.INSUFFICIENT_EVIDENCE;
            case "FAILED" -> QueryStatus.FAILED;
            case "PARTIAL", "PARTIAL_EVIDENCE" -> (validatedClaims == 0 && partialClaims == 0)
                    ? QueryStatus.INSUFFICIENT_EVIDENCE
                    : QueryStatus.PARTIAL;
            case "ANSWERED" -> {
                if (validatedClaims == 0 && partialClaims == 0) {
                    notes.add("ANSWERED downgraded to INSUFFICIENT_EVIDENCE: zero validated claims.");
                    yield QueryStatus.INSUFFICIENT_EVIDENCE;
                }
                if (partialClaims > 0 || unsupportedClaims > 0 || invalidRefClaims > 0
                        || invalidQuoteClaims > 0 || reviewClaims > 0 || !rejectedEvidenceIds.isEmpty()) {
                    notes.add("ANSWERED downgraded to PARTIAL due to unvalidated claims, invalid quotations, or rejected evidence.");
                    yield QueryStatus.PARTIAL;
                }
                yield QueryStatus.ANSWERED;
            }
            default -> QueryStatus.FAILED;
        };
    }
}
