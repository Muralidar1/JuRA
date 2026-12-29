package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface CorpusReleaseRepository extends JpaRepository<CorpusRelease, UUID> {

    Optional<CorpusRelease> findByReleaseTag(String releaseTag);

    List<CorpusRelease> findByStatusOrderByCreatedAtDesc(CorpusReleaseStatus status);

    Optional<CorpusRelease> findFirstByStatusOrderByPublishedAtDesc(CorpusReleaseStatus status);
}
