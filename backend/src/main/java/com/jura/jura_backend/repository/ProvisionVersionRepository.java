package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface ProvisionVersionRepository extends JpaRepository<ProvisionVersion, UUID> {

    List<ProvisionVersion> findByProvisionIdOrderByVersionNumberAsc(UUID provisionId);

    Optional<ProvisionVersion> findByProvisionIdAndVersionNumber(UUID provisionId, Integer versionNumber);

    List<ProvisionVersion> findByInstrumentId(UUID instrumentId);

    List<ProvisionVersion> findByLegalStatusAndVerificationStatus(
            LegalStatus legalStatus, VerificationStatus verificationStatus);
}
