package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.LegalChunk;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface LegalChunkRepository extends JpaRepository<LegalChunk, UUID> {

    Optional<LegalChunk> findByChunkId(String chunkId);

    Optional<LegalChunk> findByQdrantPointId(UUID qdrantPointId);

    List<LegalChunk> findByChunkIdIn(Collection<String> chunkIds);

    @EntityGraph(attributePaths = {"instrument", "provision", "provisionVersion", "sourceDocument"})
    List<LegalChunk> findByCorpusReleaseIdAndChunkIdIn(UUID corpusReleaseId, Collection<String> chunkIds);

    long countByCorpusReleaseId(UUID corpusReleaseId);

    List<LegalChunk> findByCorpusReleaseIdAndSourceDocumentIdOrderByPageStartAscChunkIndexAsc(
            UUID corpusReleaseId, UUID sourceDocumentId);

    List<LegalChunk> findByCorpusReleaseIdAndProvisionVersionIdOrderByChunkIndexAsc(
            UUID corpusReleaseId, UUID provisionVersionId);

    List<LegalChunk> findByCorpusReleaseIdAndProvisionIdAndProvisionVersionIdInOrderByChunkIndexAsc(
            UUID corpusReleaseId, UUID provisionId, Collection<UUID> eligibleVersionIds);

    @Query("""
            SELECT lc FROM LegalChunk lc
            WHERE lc.corpusRelease.id = :corpusReleaseId
              AND lc.provisionVersion.id IN :eligibleVersionIds
              AND lc.sectionOrRule IS NOT NULL
              AND lower(trim(lc.sectionOrRule)) IN :sectionNumbers
            ORDER BY lc.chunkIndex ASC, lc.chunkId ASC
            """)
    List<LegalChunk> findExactIdentifierMatches(
            @Param("corpusReleaseId") UUID corpusReleaseId,
            @Param("eligibleVersionIds") Collection<UUID> eligibleVersionIds,
            @Param("sectionNumbers") Collection<String> sectionNumbers);

    interface FullTextChunkHitProjection {
        String getChunkId();
        UUID getInstrumentId();
        UUID getProvisionId();
        UUID getProvisionVersionId();
        UUID getDocumentId();
        String getSectionOrRule();
        String getUnitType();
        String getHeading();
        Integer getPageStart();
        Integer getPageEnd();
        Double getScore();
    }

    /**
     * PostgreSQL full-text search scoped strictly to a corpus release and Java-approved
     * eligible provision-version IDs, returning raw ts_rank_cd scores.
     */
    @Query(
        value = """
            SELECT lc.chunk_id AS chunkId,
                   lc.instrument_id AS instrumentId,
                   lc.provision_id AS provisionId,
                   lc.provision_version_id AS provisionVersionId,
                   lc.source_document_id AS documentId,
                   lc.section_or_rule AS sectionOrRule,
                   lc.unit_type AS unitType,
                   lc.heading AS heading,
                   lc.page_start AS pageStart,
                   lc.page_end AS pageEnd,
                   CAST(ts_rank_cd(lc.search_vector, websearch_to_tsquery('english', :queryText)) AS double precision) AS score
            FROM legal_chunks lc
            WHERE lc.corpus_release_id = :corpusReleaseId
              AND lc.provision_version_id IN (:eligibleVersionIds)
              AND lc.search_vector @@ websearch_to_tsquery('english', :queryText)
            ORDER BY score DESC, lc.chunk_id ASC
            LIMIT :limit
            """,
        nativeQuery = true
    )
    List<FullTextChunkHitProjection> searchFullTextInReleaseAndVersions(
            @Param("corpusReleaseId") UUID corpusReleaseId,
            @Param("eligibleVersionIds") Collection<UUID> eligibleVersionIds,
            @Param("queryText") String queryText,
            @Param("limit") int limit);

    /**
     * PostgreSQL full-text search scoped strictly to a specific corpus release.
     * Uses the GIN-indexed `search_vector` column defined in V5__legal_chunks_schema.sql.
     */
    @Query(
        value = """
            SELECT lc.*
            FROM legal_chunks lc
            WHERE lc.corpus_release_id = :corpusReleaseId
              AND lc.search_vector @@ websearch_to_tsquery('english', :queryText)
            ORDER BY ts_rank_cd(lc.search_vector, websearch_to_tsquery('english', :queryText)) DESC
            LIMIT :limit
            """,
        nativeQuery = true
    )
    List<LegalChunk> searchFullTextInRelease(
            @Param("corpusReleaseId") UUID corpusReleaseId,
            @Param("queryText") String queryText,
            @Param("limit") int limit);
}
