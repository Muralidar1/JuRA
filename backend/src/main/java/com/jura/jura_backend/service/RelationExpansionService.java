package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.RelationExpandRequest;
import com.jura.jura_backend.dto.corpus.RelationExpandResponse;
import com.jura.jura_backend.dto.corpus.RelationExpandResponse.InspectedRelationDto;
import com.jura.jura_backend.dto.corpus.RelationExpandResponse.LinkedChunkDto;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.ProvisionRelationRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class RelationExpansionService {

    private static final Set<ProvisionRelationType> ALLOWED_RELATION_TYPES = EnumSet.of(
            ProvisionRelationType.REFERS_TO,
            ProvisionRelationType.DEFINES,
            ProvisionRelationType.AMENDS,
            ProvisionRelationType.REPEALS,
            ProvisionRelationType.REPLACES,
            ProvisionRelationType.SUBSTITUTES,
            ProvisionRelationType.DEPENDS_ON,
            ProvisionRelationType.RELATED_TO,
            ProvisionRelationType.INTERPRETS,
            ProvisionRelationType.DERIVED_FROM_RULES,
            ProvisionRelationType.TRANSITION_FROM,
            ProvisionRelationType.TRANSITION_TO
    );

    private final ProvisionRelationRepository provisionRelationRepository;
    private final LegalChunkRepository legalChunkRepository;

    @Transactional(readOnly = true)
    public RelationExpandResponse expand(RelationExpandRequest request) {
        if (request.getCorpusReleaseId() == null) {
            throw new InvalidRequestException("corpus_release_id is mandatory for relation expansion");
        }
        if (request.getEligibleProvisionVersionIds() == null) {
            throw new InvalidRequestException("eligible_provision_version_ids is mandatory for relation expansion");
        }
        if (request.getSourceProvisionIds() == null) {
            throw new InvalidRequestException("source_provision_ids is mandatory for relation expansion");
        }

        Set<UUID> eligibleVersionSet = new LinkedHashSet<>(request.getEligibleProvisionVersionIds());
        List<UUID> sourceProvisionIds = request.getSourceProvisionIds().stream().distinct().toList();
        int maxExpansions = request.getMaxExpansions() != null ? Math.min(Math.max(request.getMaxExpansions(), 0), 20) : 5;

        if (eligibleVersionSet.isEmpty() || sourceProvisionIds.isEmpty() || maxExpansions == 0) {
            return RelationExpandResponse.builder()
                    .corpusReleaseId(request.getCorpusReleaseId())
                    .inspectedRelations(List.of())
                    .linkedChunks(List.of())
                    .build();
        }

        List<ProvisionRelation> outgoing = provisionRelationRepository
                .findBySourceProvisionIdInOrderByRelationTypeAscIdAsc(sourceProvisionIds);

        List<InspectedRelationDto> inspected = new ArrayList<>();
        List<LinkedChunkDto> linked = new ArrayList<>();
        Set<String> seenChunkIds = new LinkedHashSet<>();
        Set<UUID> expandedTargetProvisions = new LinkedHashSet<>();

        for (ProvisionRelation rel : outgoing) {
            UUID relId = rel.getId();
            UUID srcProvId = rel.getSourceProvision().getId();
            UUID tgtProvId = rel.getTargetProvision().getId();
            UUID srcVerId = rel.getSourceVersion() != null ? rel.getSourceVersion().getId() : null;
            UUID tgtVerId = rel.getTargetVersion() != null ? rel.getTargetVersion().getId() : null;
            VerificationStatus verStatus = rel.getVerificationStatus();

            if (rel.getRelationType() == null || !ALLOWED_RELATION_TYPES.contains(rel.getRelationType())) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType() != null ? rel.getRelationType().name() : "UNKNOWN")
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus != null ? verStatus.name() : "UNKNOWN")
                        .included(false)
                        .exclusionReason("DISALLOWED_RELATION_TYPE")
                        .build());
                continue;
            }

            if (verStatus != VerificationStatus.VERIFIED) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus != null ? verStatus.name() : "UNKNOWN")
                        .included(false)
                        .exclusionReason("UNVERIFIED_RELATION")
                        .build());
                continue;
            }

            if (rel.getTargetVersion() != null && rel.getTargetVersion().getVerificationStatus() != VerificationStatus.VERIFIED) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus.name())
                        .included(false)
                        .exclusionReason("UNVERIFIED_TARGET_VERSION")
                        .build());
                continue;
            }

            if (tgtVerId != null && !eligibleVersionSet.contains(tgtVerId)) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus.name())
                        .included(false)
                        .exclusionReason("TARGET_VERSION_TEMPORALLY_INELIGIBLE")
                        .build());
                continue;
            }

            if (expandedTargetProvisions.contains(tgtProvId)) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus.name())
                        .included(false)
                        .exclusionReason("DUPLICATE_TARGET_PROVISION")
                        .build());
                continue;
            }

            if (linked.size() >= maxExpansions) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus.name())
                        .included(false)
                        .exclusionReason("EXPANSION_LIMIT_REACHED")
                        .build());
                continue;
            }

            List<UUID> allowedVersionsForTarget = tgtVerId != null
                    ? List.of(tgtVerId)
                    : new ArrayList<>(eligibleVersionSet);

            List<LegalChunk> candidateChunks = legalChunkRepository
                    .findByCorpusReleaseIdAndProvisionIdAndProvisionVersionIdInOrderByChunkIndexAsc(
                            request.getCorpusReleaseId(), tgtProvId, allowedVersionsForTarget);

            if (candidateChunks.isEmpty()) {
                inspected.add(InspectedRelationDto.builder()
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .sourceVersionId(srcVerId)
                        .targetVersionId(tgtVerId)
                        .verificationStatus(verStatus.name())
                        .included(false)
                        .exclusionReason("NO_ELIGIBLE_CHUNKS_IN_RELEASE")
                        .build());
                continue;
            }

            expandedTargetProvisions.add(tgtProvId);
            boolean addedAny = false;
            boolean hitLimit = false;
            for (LegalChunk chunk : candidateChunks) {
                if (linked.size() >= maxExpansions) {
                    hitLimit = true;
                    break;
                }
                if (!seenChunkIds.add(chunk.getChunkId())) {
                    continue;
                }
                addedAny = true;
                linked.add(LinkedChunkDto.builder()
                        .chunkId(chunk.getChunkId())
                        .pointId(chunk.getQdrantPointId() != null ? chunk.getQdrantPointId().toString() : null)
                        .instrumentId(chunk.getInstrument() != null ? chunk.getInstrument().getId() : null)
                        .provisionId(chunk.getProvision() != null ? chunk.getProvision().getId() : null)
                        .provisionVersionId(chunk.getProvisionVersion() != null ? chunk.getProvisionVersion().getId() : null)
                        .documentId(chunk.getSourceDocument() != null ? chunk.getSourceDocument().getId() : null)
                        .corpusReleaseId(chunk.getCorpusRelease() != null ? chunk.getCorpusRelease().getId() : null)
                        .sectionNumber(chunk.getSectionOrRule())
                        .heading(chunk.getHeading())
                        .pageStart(chunk.getPageStart())
                        .pageEnd(chunk.getPageEnd())
                        .relationId(relId)
                        .relationType(rel.getRelationType().name())
                        .sourceProvisionId(srcProvId)
                        .targetProvisionId(tgtProvId)
                        .expansionDepth(1)
                        .reason("1-hop verified " + rel.getRelationType().name() + " relation from provision " + srcProvId)
                        .build());
            }

            String exclusionReason = null;
            if (!addedAny) {
                exclusionReason = hitLimit ? "EXPANSION_LIMIT_REACHED" : "DUPLICATE_LINKED_EVIDENCE";
            }

            inspected.add(InspectedRelationDto.builder()
                    .relationId(relId)
                    .relationType(rel.getRelationType().name())
                    .sourceProvisionId(srcProvId)
                    .targetProvisionId(tgtProvId)
                    .sourceVersionId(srcVerId)
                    .targetVersionId(tgtVerId)
                    .verificationStatus(verStatus.name())
                    .included(addedAny)
                    .exclusionReason(exclusionReason)
                    .build());
        }

        return RelationExpandResponse.builder()
                .corpusReleaseId(request.getCorpusReleaseId())
                .inspectedRelations(inspected)
                .linkedChunks(linked)
                .build();
    }
}
