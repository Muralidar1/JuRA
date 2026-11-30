package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.ChunkSearchRequest;
import com.jura.jura_backend.dto.corpus.ChunkSearchResponse;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.enums.LegalUnitType;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.LegalChunkRepository.FullTextChunkHitProjection;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.Set;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class ChunkSearchServiceTest {

    @Mock
    private LegalChunkRepository legalChunkRepository;

    @InjectMocks
    private ChunkSearchService service;

    @Test
    void rejectsMissingEligibilityListAndAbstainsOnEmptyList() {
        UUID relId = UUID.randomUUID();
        assertThatThrownBy(() -> service.search(ChunkSearchRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(null)
                .query("Section 2")
                .build()))
                .isInstanceOf(InvalidRequestException.class);

        ChunkSearchResponse empty = service.search(ChunkSearchRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(List.of())
                .query("Section 2")
                .build());

        assertThat(empty.getTotalHits()).isZero();
        assertThat(empty.getResults()).isEmpty();
        verifyNoInteractions(legalChunkRepository);
    }

    @Test
    void identifierOnlyQueryMatchesMetadataWithoutRequiringNonEmptyFtsQuery() {
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        LegalChunk chunk = LegalChunk.builder()
                .chunkId("cpa-s34-0")
                .provision(Provision.builder().id(UUID.randomUUID()).build())
                .provisionVersion(ProvisionVersion.builder().id(verId).build())
                .sectionOrRule("34")
                .unitType(LegalUnitType.SECTION)
                .build();

        when(legalChunkRepository.findExactIdentifierMatches(relId, List.of(verId), Set.of("34")))
                .thenReturn(List.of(chunk));

        ChunkSearchResponse res = service.search(ChunkSearchRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(List.of(verId))
                .query("  section   34 ")
                .limit(10)
                .build());

        assertThat(res.getTotalHits()).isZero();
        assertThat(res.getResults()).isEmpty();
        assertThat(res.getExactIdentifierMatches()).hasSize(1);
        assertThat(res.getExactIdentifierMatches().get(0).getChunkId()).isEqualTo("cpa-s34-0");
        assertThat(res.getExactIdentifierMatches().get(0).getRank()).isNull();
        assertThat(res.getExactIdentifierMatches().get(0).getScore()).isNull();
        assertThat(res.getExactIdentifierMatches().get(0).getExactIdentifierMatch()).isTrue();
        assertThat(res.getExactIdentifierMatches().get(0).getMatchedIdentifier()).isEqualTo("SECTION:34");
        verify(legalChunkRepository, never()).searchFullTextInReleaseAndVersions(any(), any(), any(), anyInt());
    }

    @Test
    void preservesSeparateExactIdentifierMatchesAndGenuineFtsRanksWithoutDistortion() {
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        LegalChunk exactOnlyChunk = LegalChunk.builder()
                .chunkId("cpa-s34-exact-only")
                .provision(Provision.builder().id(UUID.randomUUID()).build())
                .provisionVersion(ProvisionVersion.builder().id(verId).build())
                .sectionOrRule("34")
                .unitType(LegalUnitType.SECTION)
                .build();

        when(legalChunkRepository.findExactIdentifierMatches(relId, List.of(verId), Set.of("34")))
                .thenReturn(List.of(exactOnlyChunk));

        FullTextChunkHitProjection projFts1 = mock(FullTextChunkHitProjection.class);
        when(projFts1.getChunkId()).thenReturn("cpa-s35-0");
        when(projFts1.getProvisionVersionId()).thenReturn(verId);
        when(projFts1.getSectionOrRule()).thenReturn("35");
        when(projFts1.getUnitType()).thenReturn("SECTION");
        when(projFts1.getScore()).thenReturn(0.742);

        when(legalChunkRepository.searchFullTextInReleaseAndVersions(relId, List.of(verId), "fifty lakh", 10))
                .thenReturn(List.of(projFts1));

        ChunkSearchResponse res = service.search(ChunkSearchRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(List.of(verId))
                .query("Section 34 fifty lakh")
                .limit(10)
                .build());

        assertThat(res.getSearchConfig()).isEqualTo("english");
        // Genuine FTS list contains only FTS hits; exact-only match does not push FTS hit from rank 1 to rank 2
        assertThat(res.getTotalHits()).isEqualTo(1);
        assertThat(res.getResults()).hasSize(1);
        assertThat(res.getResults().get(0).getChunkId()).isEqualTo("cpa-s35-0");
        assertThat(res.getResults().get(0).getRank()).isEqualTo(1);
        assertThat(res.getResults().get(0).getScore()).isEqualTo(0.742);
        assertThat(res.getResults().get(0).getExactIdentifierMatch()).isFalse();

        // Exact identifier match is preserved separately with null rank and null FTS score
        assertThat(res.getExactIdentifierMatches()).hasSize(1);
        assertThat(res.getExactIdentifierMatches().get(0).getChunkId()).isEqualTo("cpa-s34-exact-only");
        assertThat(res.getExactIdentifierMatches().get(0).getRank()).isNull();
        assertThat(res.getExactIdentifierMatches().get(0).getScore()).isNull();
        assertThat(res.getExactIdentifierMatches().get(0).getExactIdentifierMatch()).isTrue();
        assertThat(res.getExactIdentifierMatches().get(0).getMatchedIdentifier()).isEqualTo("SECTION:34");
    }

    @Test
    void supportsSubsectionsRulesArticlesAndPreservesMeaningfulNumbers() {
        var sub = ChunkSearchService.normalizeQueryAndExtractIdentifiers("Section 34(1)(a)");
        assertThat(sub.identifiers()).extracting(ChunkSearchService.ExtractedIdentifier::canonical)
                .containsExactly("SECTION:34(1)(a)");
        assertThat(sub.remainingFtsQuery()).isEmpty();

        var rule = ChunkSearchService.normalizeQueryAndExtractIdentifiers("Rule 4(2) fee");
        assertThat(rule.identifiers()).extracting(ChunkSearchService.ExtractedIdentifier::canonical)
                .containsExactly("RULE:4(2)");
        assertThat(rule.remainingFtsQuery()).isEqualTo("fee");

        var art = ChunkSearchService.normalizeQueryAndExtractIdentifiers("Art. 21 personal liberty");
        assertThat(art.identifiers()).extracting(ChunkSearchService.ExtractedIdentifier::canonical)
                .containsExactly("ARTICLE:21");
        assertThat(art.remainingFtsQuery()).isEqualTo("personal liberty");

        var noId = ChunkSearchService.normalizeQueryAndExtractIdentifiers("fifty lakh compensation 2020");
        assertThat(noId.identifiers()).isEmpty();
        assertThat(noId.remainingFtsQuery()).isEqualTo("fifty lakh compensation 2020");
    }

    @Test
    void nonexistentIdentifierReturnsEmptyWithoutFabrication() {
        UUID relId = UUID.randomUUID();
        UUID verId = UUID.randomUUID();
        when(legalChunkRepository.findExactIdentifierMatches(relId, List.of(verId), Set.of("999")))
                .thenReturn(List.of());

        ChunkSearchResponse res = service.search(ChunkSearchRequest.builder()
                .corpusReleaseId(relId)
                .eligibleProvisionVersionIds(List.of(verId))
                .query("Section 999")
                .limit(10)
                .build());

        assertThat(res.getTotalHits()).isZero();
        assertThat(res.getResults()).isEmpty();
        verify(legalChunkRepository, never()).searchFullTextInReleaseAndVersions(any(), any(), eq(""), anyInt());
    }
}
