package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

@Repository
public interface ProvisionRelationRepository extends JpaRepository<ProvisionRelation, UUID> {

    List<ProvisionRelation> findBySourceProvisionId(UUID sourceProvisionId);

    List<ProvisionRelation> findBySourceProvisionIdInOrderByRelationTypeAscIdAsc(Collection<UUID> sourceProvisionIds);

    List<ProvisionRelation> findByTargetProvisionId(UUID targetProvisionId);

    List<ProvisionRelation> findBySourceProvisionIdAndRelationType(
            UUID sourceProvisionId, ProvisionRelationType relationType);
}
