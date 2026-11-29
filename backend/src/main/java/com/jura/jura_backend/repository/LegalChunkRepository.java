package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.LegalChunk;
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

    List<LegalChunk> findByCorpusReleaseIdAndChunkIdIn(UUID corpusReleaseId, Collection<String> chunkIds);

    List<LegalChunk> findByCorpusReleaseIdAndSourceDocumentIdOrderByPageStartAscChunkIndexAsc(
            UUID corpusReleaseId, UUID sourceDocumentId);

    List<LegalChunk> findByCorpusReleaseIdAndProvisionVersionIdOrderByChunkIndexAsc(
            UUID corpusReleaseId, UUID provisionVersionId);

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
