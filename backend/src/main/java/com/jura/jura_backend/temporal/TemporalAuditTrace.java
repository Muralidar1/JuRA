package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.temporal.TemporalEvaluationResult.RelationAuditRecord;

import java.time.LocalDate;
import java.util.List;
import java.util.UUID;

/**
 * Phase 7.7: Traceable audit record of temporal applicability evaluation for a legal query.
 */
public record TemporalAuditTrace(
        boolean temporalFilteringApplied,
        TemporalOutcomeStatus outcomeStatus,
        DateRole evaluatedDateRole,
        LocalDate evaluatedDate,
        List<DatedFact> dateFactsConsidered,
        List<UUID> rulesApplied,
        List<UUID> versionsIncluded,
        List<ExcludedVersionRecord> versionsExcluded,
        List<RelationAuditRecord> relationsEvaluated,
        List<String> missingInformation,
        List<RuleConflict> conflicts,
        List<String> warnings
) {
    public record ExcludedVersionRecord(
            UUID provisionVersionId,
            UUID provisionId,
            VersionExclusionReason reason,
            String detail,
            boolean uncertain
    ) {}

    public static TemporalAuditTrace from(
            StructuredQueryFacts facts,
            TemporalEvaluationResult result,
            boolean temporalFilteringApplied
    ) {
        List<DatedFact> dateFacts = facts == null ? List.of() : List.copyOf(facts.dateFacts().values());
        List<UUID> rulesApplied = result.decisions().stream()
                .flatMap(d -> d.appliedRuleIds().stream())
                .distinct()
                .toList();
        List<ExcludedVersionRecord> excluded = result.decisions().stream()
                .filter(d -> !d.eligible())
                .map(d -> new ExcludedVersionRecord(
                        d.provisionVersionId(),
                        d.provisionId(),
                        d.exclusionReason(),
                        d.detail(),
                        d.uncertain()
                ))
                .toList();

        return new TemporalAuditTrace(
                temporalFilteringApplied,
                result.status(),
                result.evaluatedDateRole(),
                result.evaluatedDate(),
                dateFacts,
                rulesApplied,
                result.eligibleProvisionVersionIds(),
                excluded,
                result.relationsEvaluated(),
                result.missingFacts(),
                result.conflicts(),
                result.warnings()
        );
    }
}
