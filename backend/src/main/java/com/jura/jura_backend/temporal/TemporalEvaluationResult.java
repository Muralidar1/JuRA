package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
import com.jura.jura_backend.entity.enums.VerificationStatus;

import java.time.LocalDate;
import java.util.List;
import java.util.UUID;

/**
 * Complete deterministic result from evaluating temporal applicability of candidate provision versions.
 */
public record TemporalEvaluationResult(
        TemporalOutcomeStatus status,
        DateRole evaluatedDateRole,
        LocalDate evaluatedDate,
        List<UUID> eligibleProvisionVersionIds,
        List<UUID> excludedProvisionVersionIds,
        List<UUID> uncertainProvisionVersionIds,
        List<VersionDecision> decisions,
        List<RuleConflict> conflicts,
        List<RelationAuditRecord> relationsEvaluated,
        List<String> missingFacts,
        List<String> warnings
) {
    public record RelationAuditRecord(
            UUID relationId,
            ProvisionRelationType relationType,
            VerificationStatus verificationStatus,
            UUID sourceVersionId,
            UUID targetVersionId
    ) {}

    public TemporalEvaluationResult {
        eligibleProvisionVersionIds = eligibleProvisionVersionIds == null ? List.of() : List.copyOf(eligibleProvisionVersionIds);
        excludedProvisionVersionIds = excludedProvisionVersionIds == null ? List.of() : List.copyOf(excludedProvisionVersionIds);
        uncertainProvisionVersionIds = uncertainProvisionVersionIds == null ? List.of() : List.copyOf(uncertainProvisionVersionIds);
        decisions = decisions == null ? List.of() : List.copyOf(decisions);
        conflicts = conflicts == null ? List.of() : List.copyOf(conflicts);
        relationsEvaluated = relationsEvaluated == null ? List.of() : List.copyOf(relationsEvaluated);
        missingFacts = missingFacts == null ? List.of() : List.copyOf(missingFacts);
        warnings = warnings == null ? List.of() : List.copyOf(warnings);
    }
}
