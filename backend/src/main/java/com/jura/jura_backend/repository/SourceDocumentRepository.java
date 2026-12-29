package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface SourceDocumentRepository extends JpaRepository<SourceDocument, UUID> {

    Optional<SourceDocument> findBySourceCode(String sourceCode);

    List<SourceDocument> findByInstrumentId(UUID instrumentId);

    List<SourceDocument> findByVerificationStatus(VerificationStatus verificationStatus);
}
