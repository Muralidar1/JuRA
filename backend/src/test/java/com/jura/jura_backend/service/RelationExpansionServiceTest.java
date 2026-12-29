package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.RelationExpandRequest;
import com.jura.jura_backend.dto.corpus.RelationExpandResponse;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.ProvisionRelationRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class RelationExpansionServiceTest {

    @Mock
    private ProvisionRelationRepository provisionRelationRepository;

    @Mock
    private LegalChunkRepository legalChunkRepository;

    @InjectMocks
    private RelationExpansionService service;

    @Test
    void expandsOnlyVerifiedRelationsWithinEligibleVersionsAndExcludesPendingOrIneligible() {
        UUID relId = UUID.randomUUID();
        UUID srcProv = UUID.randomUUID();
        UUID tgtVerified = UUID.randomUUID();
        UUID tgtPending = UUID.randomUUID();
        UUID tgtIneligible = UUID.randomUUID();
        UUID eligibleVer = UUID.randomUUID();
        UUID ineligibleVer = UUID.randomUUID();

        ProvisionRelation verified = ProvisionRelation.builder()
                .id(UUID.randomUUID())
                .sourceProvision(Provision.builder().id(srcProv).build())
                .targetProvision(Provision.builder().id(tgtVerified).build())
                .targetVersion(ProvisionVersion.builder().id(eligibleVer).verificationStatus(VerificationStatus.VERIFIED).build())
                .relationType(ProvisionRelationType.REFERS_TO)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        ProvisionRelation pending = ProvisionRelation.builder()
                .id(UUID.randomUUID())
                .sourceProvision(Provision.builder().id(srcProv).build())
                .targetProvision(Provision.builder().id(tgtPending).build())
                .relationType(ProvisionRelationType.DEFINES)
                .verificationStatus(VerificationStatus.PENDING_REVIEW)
                .build();

        ProvisionRelation ineligible = ProvisionRelation.builder()
                .id(UUID.randomUUID())
                .sourceProvision(Provision.builder().id(srcProv).build())
                .targetProvision(Provision.builder().id(tgtIneligible).build())
                .targetVersion(ProvisionVersion.builder().id(ineligibleVer).verificationStatus(VerificationStatus.VERIFIED).build())
                .relationType(ProvisionRelationType.DEPENDS_ON)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        ProvisionRelation unverifiedTargetVersion = ProvisionRelation.builder()
                .id(UUID.randomUUID())
                .sourceProvision(Provision.builder().id(srcProv).build())
                .targetProvision(Provision.builder().id(UUID.randomUUID()).build())
                .targetVersion(ProvisionVersion.builder().id(eligibleVer).verificationStatus(VerificationStatus.PENDING_REVIEW).build())
                .relationType(ProvisionRelationType.RELATED_TO)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        when(provisionRelationRepository.findBySourceProvisionIdInOrderByRelationTypeAscIdAsc(List.of(srcProv)))
                .thenReturn(List.of(verified, pending, ineligible, unverifiedTargetVersion));

        LegalChunk linkedChunk = LegalChunk.builder()
                .id(UUID.randomUUID())
                .chunkId("linked-chunk-1")
                .qdrantPointId(UUID.randomUUID())
                .instrument(Instrument.builder().id(UUID.randomUUID()).build())
                .provision(Provision.builder().id(tgtVerified).build())
                .provisionVersion(ProvisionVersion.builder().id(eligibleVer).build())
                .sourceDocument(SourceDocument.builder().id(UUID.randomUUID()).build())
                .corpusRelease(CorpusRelease.builder().id(relId).build())
                .sectionOrRule("47")
                .pageStart(1)
                .pageEnd(1)
                .build();

        when(legalChunkRepository.findByCorpusReleaseIdAndProvisionIdAndProvisionVersionIdInOrderByChunkIndexAsc(
                relId, tgtVerified, List.of(eligibleVer)))
                .thenReturn(List.of(linkedChunk));

        RelationExpandResponse res = service.expand(RelationExpandRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(List.of(eligibleVer))
                .sourceProvisionIds(List.of(srcProv))
                .maxExpansions(5)
                .build());

        assertThat(res.getLinkedChunks()).hasSize(1);
        assertThat(res.getLinkedChunks().get(0).getChunkId()).isEqualTo("linked-chunk-1");
        assertThat(res.getLinkedChunks().get(0).getExpansionDepth()).isEqualTo(1);
        assertThat(res.getInspectedRelations()).hasSize(4);
        assertThat(res.getInspectedRelations())
                .filteredOn(r -> !r.isIncluded())
                .extracting(RelationExpandResponse.InspectedRelationDto::getExclusionReason)
                .containsExactlyInAnyOrder("UNVERIFIED_RELATION", "TARGET_VERSION_TEMPORALLY_INELIGIBLE", "UNVERIFIED_TARGET_VERSION");
    }

    @Test
    void enforcesGlobalExpansionLimitAcrossMultipleSourcesWithoutLettingDuplicatesConsumeLimit() {
        UUID relId = UUID.randomUUID();
        UUID srcProv1 = UUID.randomUUID();
        UUID srcProv2 = UUID.randomUUID();
        UUID tgt1 = UUID.randomUUID();
        UUID tgt2 = UUID.randomUUID();
        UUID tgt3 = UUID.randomUUID();
        UUID eligibleVer = UUID.randomUUID();

        ProvisionRelation rel1 = ProvisionRelation.builder()
                .id(UUID.fromString("00000000-0000-0000-0000-000000000001"))
                .sourceProvision(Provision.builder().id(srcProv1).build())
                .targetProvision(Provision.builder().id(tgt1).build())
                .targetVersion(ProvisionVersion.builder().id(eligibleVer).verificationStatus(VerificationStatus.VERIFIED).build())
                .relationType(ProvisionRelationType.REFERS_TO)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        // Duplicate target provision from srcProv2 should NOT consume global limit
        ProvisionRelation relDup = ProvisionRelation.builder()
                .id(UUID.fromString("00000000-0000-0000-0000-000000000002"))
                .sourceProvision(Provision.builder().id(srcProv2).build())
                .targetProvision(Provision.builder().id(tgt1).build())
                .targetVersion(ProvisionVersion.builder().id(eligibleVer).verificationStatus(VerificationStatus.VERIFIED).build())
                .relationType(ProvisionRelationType.REFERS_TO)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        ProvisionRelation rel2 = ProvisionRelation.builder()
                .id(UUID.fromString("00000000-0000-0000-0000-000000000003"))
                .sourceProvision(Provision.builder().id(srcProv2).build())
                .targetProvision(Provision.builder().id(tgt2).build())
                .targetVersion(ProvisionVersion.builder().id(eligibleVer).verificationStatus(VerificationStatus.VERIFIED).build())
                .relationType(ProvisionRelationType.DEFINES)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        // Third eligible relation exceeds global maxExpansions=2
        ProvisionRelation rel3 = ProvisionRelation.builder()
                .id(UUID.fromString("00000000-0000-0000-0000-000000000004"))
                .sourceProvision(Provision.builder().id(srcProv1).build())
                .targetProvision(Provision.builder().id(tgt3).build())
                .targetVersion(ProvisionVersion.builder().id(eligibleVer).verificationStatus(VerificationStatus.VERIFIED).build())
                .relationType(ProvisionRelationType.INTERPRETS)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        when(provisionRelationRepository.findBySourceProvisionIdInOrderByRelationTypeAscIdAsc(List.of(srcProv1, srcProv2)))
                .thenReturn(List.of(rel1, relDup, rel2, rel3));

        LegalChunk c1 = LegalChunk.builder()
                .id(UUID.randomUUID()).chunkId("linked-1")
                .provision(Provision.builder().id(tgt1).build())
                .provisionVersion(ProvisionVersion.builder().id(eligibleVer).build())
                .corpusRelease(CorpusRelease.builder().id(relId).build())
                .build();
        LegalChunk c2 = LegalChunk.builder()
                .id(UUID.randomUUID()).chunkId("linked-2")
                .provision(Provision.builder().id(tgt2).build())
                .provisionVersion(ProvisionVersion.builder().id(eligibleVer).build())
                .corpusRelease(CorpusRelease.builder().id(relId).build())
                .build();

        when(legalChunkRepository.findByCorpusReleaseIdAndProvisionIdAndProvisionVersionIdInOrderByChunkIndexAsc(
                relId, tgt1, List.of(eligibleVer))).thenReturn(List.of(c1));
        when(legalChunkRepository.findByCorpusReleaseIdAndProvisionIdAndProvisionVersionIdInOrderByChunkIndexAsc(
                relId, tgt2, List.of(eligibleVer))).thenReturn(List.of(c2));

        RelationExpandResponse res = service.expand(RelationExpandRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(List.of(eligibleVer))
                .sourceProvisionIds(List.of(srcProv1, srcProv2))
                .maxExpansions(2)
                .build());

        assertThat(res.getLinkedChunks()).extracting(RelationExpandResponse.LinkedChunkDto::getChunkId)
                .containsExactly("linked-1", "linked-2");
        assertThat(res.getInspectedRelations())
                .filteredOn(r -> !r.isIncluded())
                .extracting(RelationExpandResponse.InspectedRelationDto::getExclusionReason)
                .containsExactlyInAnyOrder("DUPLICATE_TARGET_PROVISION", "EXPANSION_LIMIT_REACHED");
    }
}
