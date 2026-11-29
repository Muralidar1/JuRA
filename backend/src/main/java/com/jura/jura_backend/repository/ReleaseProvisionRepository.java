package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.ReleaseProvision;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface ReleaseProvisionRepository extends JpaRepository<ReleaseProvision, UUID> {

    List<ReleaseProvision> findByCorpusReleaseId(UUID corpusReleaseId);

    boolean existsByCorpusReleaseIdAndProvisionVersionId(UUID corpusReleaseId, UUID provisionVersionId);
}
