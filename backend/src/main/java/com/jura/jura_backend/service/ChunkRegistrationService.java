package com.jura.jura_backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationItemDto;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationRequest;
import com.jura.jura_backend.dto.corpus.ChunkRegistrationResponse;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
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
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class ChunkRegistrationService {

    private final CorpusReleaseRepository corpusReleaseRepository;
    private final InstrumentRepository instrumentRepository;
    private final ProvisionRepository provisionRepository;
    private final ProvisionVersionRepository provisionVersionRepository;
    private final SourceDocumentRepository sourceDocumentRepository;
    private final ReleaseProvisionRepository releaseProvisionRepository;
    private final LegalChunkRepository legalChunkRepository;
    private final ObjectMapper objectMapper;

    @Transactional
    public ChunkRegistrationResponse registerChunks(ChunkRegistrationRequest request) {
        UUID releaseId = request.getCorpusReleaseId();
        CorpusRelease release = corpusReleaseRepository.findById(releaseId)
                .orElseThrow(() -> new ResourceNotFoundException("CorpusRelease not found: " + releaseId));

        // 1. Deduplicate identical items within the incoming batch; reject conflicting duplicates
        Map<String, ChunkRegistrationItemDto> uniqueBatchItems = new LinkedHashMap<>();
        for (ChunkRegistrationItemDto item : request.getChunks()) {
            String cid = item.getChunkId().trim();
            ChunkRegistrationItemDto prior = uniqueBatchItems.get(cid);
            if (prior != null) {
                if (!itemsMatch(prior, item)) {
                    throw new DuplicateResourceException(
                            "Conflicting duplicate chunkId in batch: " + cid);
                }
                continue;
            }
            uniqueBatchItems.put(cid, item);
        }

        List<String> registeredIds = new ArrayList<>();
        List<String> alreadyExistingIds = new ArrayList<>();

        for (Map.Entry<String, ChunkRegistrationItemDto> entry : uniqueBatchItems.entrySet()) {
            String cid = entry.getKey();
            ChunkRegistrationItemDto item = entry.getValue();

            validateBounds(item);

            // 2. Verify authoritative Java/PostgreSQL entity existence and relationships
            Instrument instrument = instrumentRepository.findById(item.getInstrumentId())
                    .orElseThrow(() -> new ResourceNotFoundException("Instrument not found: " + item.getInstrumentId()));
            Provision provision = provisionRepository.findById(item.getProvisionId())
                    .orElseThrow(() -> new ResourceNotFoundException("Provision not found: " + item.getProvisionId()));
            ProvisionVersion provisionVersion = provisionVersionRepository.findById(item.getProvisionVersionId())
                    .orElseThrow(() -> new ResourceNotFoundException("ProvisionVersion not found: " + item.getProvisionVersionId()));
            SourceDocument sourceDocument = sourceDocumentRepository.findById(item.getSourceDocumentId())
                    .orElseThrow(() -> new ResourceNotFoundException("SourceDocument not found: " + item.getSourceDocumentId()));

            validateAuthoritativeRelationships(
                    releaseId, instrument, provision, provisionVersion, sourceDocument);

            // 3. Idempotency & conflict check against existing LegalChunk rows
            Optional<LegalChunk> existingOpt = legalChunkRepository.findByChunkId(cid);
            if (existingOpt.isPresent()) {
                LegalChunk existing = existingOpt.get();
                if (!existingMatches(existing, releaseId, item)) {
                    throw new DuplicateResourceException(
                            "Conflicting chunk text or provenance for existing chunkId: " + cid);
                }
                alreadyExistingIds.add(cid);
                continue;
            }

            Optional<LegalChunk> byPointId = legalChunkRepository.findByQdrantPointId(item.getQdrantPointId());
            if (byPointId.isPresent()) {
                throw new DuplicateResourceException(
                        "qdrantPointId already assigned to a different chunkId: " + item.getQdrantPointId());
            }

            ArrayNode subsectionsNode = objectMapper.createArrayNode();
            if (item.getSubsections() != null) {
                for (String sub : item.getSubsections()) {
                    if (sub != null && !sub.isBlank()) {
                        subsectionsNode.add(sub);
                    }
                }
            }

            LegalChunk entity = LegalChunk.builder()
                    .id(UUID.randomUUID())
                    .chunkId(cid)
                    .qdrantPointId(item.getQdrantPointId())
                    .instrument(instrument)
                    .provision(provision)
                    .provisionVersion(provisionVersion)
                    .sourceDocument(sourceDocument)
                    .corpusRelease(release)
                    .unitType(item.getUnitType())
                    .chapter(item.getChapter())
                    .sectionOrRule(item.getSectionOrRule())
                    .heading(item.getHeading())
                    .subsections(subsectionsNode)
                    .pageStart(item.getPageStart())
                    .pageEnd(item.getPageEnd())
                    .chunkIndex(item.getChunkIndex())
                    .totalChunksInUnit(item.getTotalChunksInUnit())
                    .chunkText(item.getChunkText())
                    .parsedConfidently(item.getParsedConfidently() != null ? item.getParsedConfidently() : Boolean.TRUE)
                    .build();

            legalChunkRepository.save(entity);
            registeredIds.add(cid);
        }

        return ChunkRegistrationResponse.builder()
                .corpusReleaseId(releaseId)
                .registeredChunkIds(registeredIds)
                .alreadyExistingChunkIds(alreadyExistingIds)
                .rejectedChunks(List.of())
                .allSucceeded(true)
                .build();
    }

    private void validateBounds(ChunkRegistrationItemDto item) {
        if (item.getPageEnd() < item.getPageStart()) {
            throw new InvalidRequestException(
                    "Invalid page range for chunkId " + item.getChunkId()
                            + ": pageEnd (" + item.getPageEnd() + ") < pageStart (" + item.getPageStart() + ")");
        }
        if (item.getChunkIndex() >= item.getTotalChunksInUnit()) {
            throw new InvalidRequestException(
                    "Invalid chunk index bounds for chunkId " + item.getChunkId()
                            + ": chunkIndex (" + item.getChunkIndex()
                            + ") >= totalChunksInUnit (" + item.getTotalChunksInUnit() + ")");
        }
    }

    private void validateAuthoritativeRelationships(
            UUID releaseId,
            Instrument instrument,
            Provision provision,
            ProvisionVersion provisionVersion,
            SourceDocument sourceDocument
    ) {
        if (!provision.getInstrument().getId().equals(instrument.getId())) {
            throw new InvalidRequestException(
                    "Provision " + provision.getId() + " does not belong to Instrument " + instrument.getId());
        }
        if (!provisionVersion.getProvision().getId().equals(provision.getId())) {
            throw new InvalidRequestException(
                    "ProvisionVersion " + provisionVersion.getId() + " does not belong to Provision " + provision.getId());
        }
        if (!provisionVersion.getInstrument().getId().equals(instrument.getId())) {
            throw new InvalidRequestException(
                    "ProvisionVersion " + provisionVersion.getId() + " does not belong to Instrument " + instrument.getId());
        }
        if (!provisionVersion.getSourceDocument().getId().equals(sourceDocument.getId())) {
            throw new InvalidRequestException(
                    "ProvisionVersion " + provisionVersion.getId() + " does not belong to SourceDocument " + sourceDocument.getId());
        }
        if (sourceDocument.getInstrument() != null
                && !sourceDocument.getInstrument().getId().equals(instrument.getId())) {
            throw new InvalidRequestException(
                    "SourceDocument " + sourceDocument.getId() + " does not belong to Instrument " + instrument.getId());
        }
        if (!releaseProvisionRepository.existsByCorpusReleaseIdAndProvisionVersionId(
                releaseId, provisionVersion.getId())) {
            throw new InvalidRequestException(
                    "ProvisionVersion " + provisionVersion.getId()
                            + " is not linked to CorpusRelease " + releaseId);
        }
    }

    private boolean itemsMatch(ChunkRegistrationItemDto a, ChunkRegistrationItemDto b) {
        return Objects.equals(a.getQdrantPointId(), b.getQdrantPointId())
                && Objects.equals(a.getInstrumentId(), b.getInstrumentId())
                && Objects.equals(a.getProvisionId(), b.getProvisionId())
                && Objects.equals(a.getProvisionVersionId(), b.getProvisionVersionId())
                && Objects.equals(a.getSourceDocumentId(), b.getSourceDocumentId())
                && Objects.equals(a.getUnitType(), b.getUnitType())
                && Objects.equals(a.getChapter(), b.getChapter())
                && Objects.equals(a.getSectionOrRule(), b.getSectionOrRule())
                && Objects.equals(a.getHeading(), b.getHeading())
                && Objects.equals(normalizeSubsections(a.getSubsections()), normalizeSubsections(b.getSubsections()))
                && Objects.equals(a.getPageStart(), b.getPageStart())
                && Objects.equals(a.getPageEnd(), b.getPageEnd())
                && Objects.equals(a.getChunkIndex(), b.getChunkIndex())
                && Objects.equals(a.getTotalChunksInUnit(), b.getTotalChunksInUnit())
                && Objects.equals(a.getChunkText(), b.getChunkText())
                && Objects.equals(normalizeParsedConfidently(a.getParsedConfidently()),
                        normalizeParsedConfidently(b.getParsedConfidently()));
    }

    private boolean existingMatches(LegalChunk existing, UUID releaseId, ChunkRegistrationItemDto item) {
        return Objects.equals(existing.getCorpusRelease().getId(), releaseId)
                && Objects.equals(existing.getQdrantPointId(), item.getQdrantPointId())
                && Objects.equals(existing.getInstrument().getId(), item.getInstrumentId())
                && Objects.equals(existing.getProvision().getId(), item.getProvisionId())
                && Objects.equals(existing.getProvisionVersion().getId(), item.getProvisionVersionId())
                && Objects.equals(existing.getSourceDocument().getId(), item.getSourceDocumentId())
                && Objects.equals(existing.getUnitType(), item.getUnitType())
                && Objects.equals(existing.getChapter(), item.getChapter())
                && Objects.equals(existing.getSectionOrRule(), item.getSectionOrRule())
                && Objects.equals(existing.getHeading(), item.getHeading())
                && Objects.equals(extractSubsections(existing.getSubsections()),
                        normalizeSubsections(item.getSubsections()))
                && Objects.equals(existing.getPageStart(), item.getPageStart())
                && Objects.equals(existing.getPageEnd(), item.getPageEnd())
                && Objects.equals(existing.getChunkIndex(), item.getChunkIndex())
                && Objects.equals(existing.getTotalChunksInUnit(), item.getTotalChunksInUnit())
                && Objects.equals(existing.getChunkText(), item.getChunkText())
                && Objects.equals(normalizeParsedConfidently(existing.getParsedConfidently()),
                        normalizeParsedConfidently(item.getParsedConfidently()));
    }

    private Boolean normalizeParsedConfidently(Boolean value) {
        return value != null ? value : Boolean.TRUE;
    }

    private List<String> normalizeSubsections(List<String> raw) {
        if (raw == null || raw.isEmpty()) {
            return List.of();
        }
        List<String> result = new ArrayList<>();
        for (String s : raw) {
            if (s != null && !s.isBlank()) {
                result.add(s);
            }
        }
        return result;
    }

    private List<String> extractSubsections(JsonNode node) {
        if (node == null || node.isNull()) {
            return List.of();
        }
        JsonNode target = node;
        if (node.isTextual()) {
            try {
                target = objectMapper.readTree(node.asText());
            } catch (Exception ignored) {
                return List.of(node.asText());
            }
        }
        if (!target.isArray()) {
            return List.of();
        }
        List<String> result = new ArrayList<>();
        for (JsonNode elem : target) {
            if (elem != null && !elem.isNull() && !elem.asText().isBlank()) {
                result.add(elem.asText());
            }
        }
        return result;
    }
}
