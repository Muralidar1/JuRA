package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.Provision;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface ProvisionRepository extends JpaRepository<Provision, UUID> {

    Optional<Provision> findByInstrumentIdAndProvisionCode(UUID instrumentId, String provisionCode);

    List<Provision> findByInstrumentId(UUID instrumentId);

    List<Provision> findByParentProvisionId(UUID parentProvisionId);
}
