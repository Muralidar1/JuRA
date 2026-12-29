package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.DateRule;
import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DateRuleType;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
import com.jura.jura_backend.entity.enums.TemporalRuleReviewStatus;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.temporal.TemporalEvaluationResult.RelationAuditRecord;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

/**
 * Deterministic Phase 7 temporal applicability engine.
 * Evaluates candidate ProvisionVersions using verified query facts, half-open
 * validity intervals [valid_from, valid_to), explicit isOpenEnded flags,
 * APPROVED DateRules, and ProvisionRelations.
 *
 * Never defaults missing dates to LocalDate.now(), never promotes
 * MODEL_SUGGESTED facts to verified facts, and never applies REVIEW_PENDING rules
 * as definitive legal rules.
 */
@Service
public class TemporalRuleEngine {

    public static final String USER_PROVIDED_DATE_WARNING =
            "The applicability assessment uses a date supplied by the user. "
                    + "This date has not been independently verified against documentary evidence. "
                    + "The assessment is conditional on the accuracy of the supplied date.";

    private static final List<DateRole> CASE_EVENT_ROLES = List.of(
            DateRole.QUERY_REFERENCE_DATE,
            DateRole.TRANSACTION_DATE,
            DateRole.CAUSE_OF_ACTION_DATE,
            DateRole.FILING_DATE,
            DateRole.PROCEEDINGS_COMMENCEMENT_DATE
    );

    public TemporalEvaluationResult evaluate(
            StructuredQueryFacts facts,
            DateRole preferredDateRole,
            List<ProvisionVersion> candidateVersions,
            List<DateRule> rules,
            List<ProvisionRelation> relations
    ) {
        List<ProvisionVersion> versions = candidateVersions == null ? List.of() : candidateVersions;
        List<DateRule> allRules = rules == null ? List.of() : rules;
        List<ProvisionRelation> allRelations = relations == null ? List.of() : relations;

        List<String> warnings = new ArrayList<>();
        if (facts != null && facts.hasUnverifiedModelSuggestedDates()) {
            warnings.add("Unverified model-suggested date facts were excluded from applicability evaluation.");
        }

        DateResolution dateResolution = resolveEvaluationDate(facts, preferredDateRole);
        if (dateResolution.date() == null) {
            List<String> missing = new ArrayList<>();
            if (facts != null) {
                missing.addAll(facts.missingFacts());
            }
            missing.add(dateResolution.missingReason());
            List<VersionDecision> decisions = versions.stream()
                    .map(v -> new VersionDecision(
                            v.getId(),
                            provisionIdOf(v),
                            false,
                            true,
                            VersionExclusionReason.MISSING_APPLICABLE_DATE,
                            dateResolution.missingReason(),
                            List.of()
                    ))
                    .toList();
            return new TemporalEvaluationResult(
                    TemporalOutcomeStatus.NEEDS_FACTS,
                    dateResolution.role(),
                    null,
                    List.of(),
                    List.of(),
                    versions.stream().map(ProvisionVersion::getId).toList(),
                    decisions,
                    List.of(),
                    List.of(),
                    missing.stream().distinct().toList(),
                    warnings
            );
        }

        if (dateResolution.source() == FactSource.USER_PROVIDED && !warnings.contains(USER_PROVIDED_DATE_WARNING)) {
            warnings.add(USER_PROVIDED_DATE_WARNING);
        }

        List<DateRule> approvedRules = allRules.stream()
                .filter(r -> r != null && r.getReviewStatus() == TemporalRuleReviewStatus.APPROVED)
                .toList();
        List<DateRule> pendingRules = allRules.stream()
                .filter(r -> r != null && r.getReviewStatus() == TemporalRuleReviewStatus.REVIEW_PENDING)
                .toList();

        List<RuleConflict> conflicts = detectApprovedRuleConflicts(approvedRules);
        Set<UUID> conflictedScopes = new LinkedHashSet<>();
        for (RuleConflict conflict : conflicts) {
            if (conflict.scopeId() != null) {
                conflictedScopes.add(conflict.scopeId());
            }
        }

        List<UUID> eligibleIds = new ArrayList<>();
        List<UUID> excludedIds = new ArrayList<>();
        List<UUID> uncertainIds = new ArrayList<>();
        List<VersionDecision> decisions = new ArrayList<>();
        Map<UUID, RelationAuditRecord> relationsEvaluated = new LinkedHashMap<>();

        for (ProvisionVersion version : versions) {
            VersionDecision decision = evaluateSingleVersion(
                    version,
                    dateResolution.role(),
                    dateResolution.date(),
                    approvedRules,
                    pendingRules,
                    allRelations,
                    conflictedScopes,
                    relationsEvaluated
            );
            decisions.add(decision);
            if (decision.eligible()) {
                eligibleIds.add(version.getId());
            } else if (decision.uncertain()) {
                uncertainIds.add(version.getId());
            } else {
                excludedIds.add(version.getId());
            }
        }

        TemporalOutcomeStatus status = determineOverallStatus(conflicts, eligibleIds, uncertainIds);
        return new TemporalEvaluationResult(
                status,
                dateResolution.role(),
                dateResolution.date(),
                eligibleIds,
                excludedIds,
                uncertainIds,
                decisions,
                conflicts,
                List.copyOf(relationsEvaluated.values()),
                facts != null ? facts.missingFacts() : List.of(),
                warnings
        );
    }

    private VersionDecision evaluateSingleVersion(
            ProvisionVersion version,
            DateRole evaluatedDateRole,
            LocalDate evaluatedDate,
            List<DateRule> approvedRules,
            List<DateRule> pendingRules,
            List<ProvisionRelation> relations,
            Set<UUID> conflictedScopes,
            Map<UUID, RelationAuditRecord> relationsEvaluated
    ) {
        UUID versionId = version.getId();
        UUID provisionId = provisionIdOf(version);
        UUID instrumentId = instrumentIdOf(version);

        if (version.getVerificationStatus() != VerificationStatus.VERIFIED) {
            return new VersionDecision(
                    versionId, provisionId, false, true,
                    VersionExclusionReason.UNVERIFIED_PROVISION_VERSION,
                    "ProvisionVersion verificationStatus is " + version.getVerificationStatus()
                            + "; VERIFIED provenance is required before definitive applicability.",
                    List.of()
            );
        }

        if (isScopeConflicted(conflictedScopes, versionId, provisionId, instrumentId)) {
            return new VersionDecision(
                    versionId, provisionId, false, true,
                    VersionExclusionReason.CONFLICTING_TEMPORAL_RULES,
                    "Conflicting APPROVED date rules exist for this version, provision, or instrument.",
                    List.of()
            );
        }

        List<DateRule> matchingApproved = rulesForVersion(approvedRules, versionId, provisionId, instrumentId);
        List<DateRule> matchingPending = rulesForVersion(pendingRules, versionId, provisionId, instrumentId);
        List<UUID> appliedRuleIds = matchingApproved.stream().map(DateRule::getId).filter(Objects::nonNull).toList();

        // Check approved rules first for approval metadata integrity, date-role alignment, and deterministic exclusions.
        for (DateRule rule : matchingApproved) {
            if (!hasValidApprovalMetadata(rule)) {
                return new VersionDecision(
                        versionId, provisionId, false, true,
                        VersionExclusionReason.INVALID_RULE_APPROVAL_METADATA,
                        "Approved rule " + rule.getId() + " lacks required reviewedBy or reviewedAt metadata.",
                        appliedRuleIds
                );
            }
            if (rule.getDateRole() == null) {
                return new VersionDecision(
                        versionId, provisionId, false, true,
                        VersionExclusionReason.MISSING_RULE_DATE_ROLE,
                        "Approved rule " + rule.getId() + " lacks an explicit dateRole.",
                        appliedRuleIds
                );
            }
            if (!isDateRoleCompatible(rule, evaluatedDateRole)) {
                return new VersionDecision(
                        versionId, provisionId, false, true,
                        VersionExclusionReason.DATE_ROLE_MISMATCH,
                        "Approved rule " + rule.getId() + " dateRole=" + rule.getDateRole()
                                + " (ruleType=" + rule.getRuleType() + ") is incompatible with evaluatedDateRole=" + evaluatedDateRole,
                        appliedRuleIds
                );
            }
            if (rule.getEffectiveDate() == null) {
                return new VersionDecision(
                        versionId, provisionId, false, true,
                        VersionExclusionReason.UNKNOWN_VALID_FROM,
                        "Approved rule " + rule.getId() + " (" + rule.getRuleType() + ") has an unknown effectiveDate.",
                        appliedRuleIds
                );
            }
            if ((rule.getRuleType() == DateRuleType.COMMENCEMENT || rule.getRuleType() == DateRuleType.AMENDMENT_EFFECTIVE)
                    && evaluatedDate.isBefore(rule.getEffectiveDate())) {
                return new VersionDecision(
                        versionId, provisionId, false, false,
                        VersionExclusionReason.BEFORE_COMMENCEMENT,
                        "Evaluated date " + evaluatedDate + " is before approved " + rule.getRuleType() + " date " + rule.getEffectiveDate(),
                        appliedRuleIds
                );
            }
            if ((rule.getRuleType() == DateRuleType.REPEAL || rule.getRuleType() == DateRuleType.SUNSET)
                    && !evaluatedDate.isBefore(rule.getEffectiveDate())) {
                return new VersionDecision(
                        versionId, provisionId, false, false,
                        VersionExclusionReason.REPEALED,
                        "Evaluated date " + evaluatedDate + " is on or after approved " + rule.getRuleType() + " date " + rule.getEffectiveDate(),
                        appliedRuleIds
                );
            }
            if (rule.getEffectiveTo() != null && !evaluatedDate.isBefore(rule.getEffectiveTo())) {
                return new VersionDecision(
                        versionId, provisionId, false, false,
                        VersionExclusionReason.ON_OR_AFTER_END_DATE,
                        "Evaluated date " + evaluatedDate + " is on or after approved rule effectiveTo " + rule.getEffectiveTo(),
                        appliedRuleIds
                );
            }
        }

        // Evaluate half-open interval [valid_from, valid_to) and explicit isOpenEnded flag.
        LocalDate validFrom = version.getValidFrom();
        LocalDate validTo = version.getValidTo();
        if (validFrom == null) {
            return new VersionDecision(
                    versionId, provisionId, false, true,
                    VersionExclusionReason.UNKNOWN_VALID_FROM,
                    "ProvisionVersion validFrom is unknown (null); commencement cannot be assumed.",
                    appliedRuleIds
            );
        }
        if (evaluatedDate.isBefore(validFrom)) {
            return new VersionDecision(
                    versionId, provisionId, false, false,
                    VersionExclusionReason.BEFORE_COMMENCEMENT,
                    "Evaluated date " + evaluatedDate + " is before validFrom " + validFrom,
                    appliedRuleIds
            );
        }
        if (validTo != null && !evaluatedDate.isBefore(validTo)) {
            return new VersionDecision(
                    versionId, provisionId, false, false,
                    VersionExclusionReason.ON_OR_AFTER_END_DATE,
                    "Evaluated date " + evaluatedDate + " is on or after validTo " + validTo + " in half-open interval [valid_from, valid_to).",
                    appliedRuleIds
            );
        }
        if (validTo == null && !version.isOpenEnded()) {
            return new VersionDecision(
                    versionId, provisionId, false, true,
                    VersionExclusionReason.UNKNOWN_VALID_TO,
                    "ProvisionVersion validTo is null and isOpenEnded is false; end of validity is unknown.",
                    appliedRuleIds
            );
        }

        // Check superseding / repealing relations targeting this version.
        VersionDecision relationDecision = evaluateRelations(
                version, evaluatedDateRole, evaluatedDate, relations, approvedRules, appliedRuleIds, relationsEvaluated);
        if (relationDecision != null) {
            return relationDecision;
        }

        // If unreviewed rules exist for this scope without any approved rule governing it, flag uncertainty.
        if (!matchingPending.isEmpty() && matchingApproved.isEmpty()) {
            return new VersionDecision(
                    versionId, provisionId, false, true,
                    VersionExclusionReason.UNREVIEWED_TEMPORAL_RULE,
                    "Only REVIEW_PENDING temporal rules exist for this scope; legal applicability is not yet verified.",
                    appliedRuleIds
            );
        }

        return new VersionDecision(
                versionId, provisionId, true, false,
                null,
                "Applicable on " + evaluatedDate + " within [" + validFrom + ", " + (validTo != null ? validTo : "open-ended") + ").",
                appliedRuleIds
        );
    }

    private VersionDecision evaluateRelations(
            ProvisionVersion target,
            DateRole evaluatedDateRole,
            LocalDate evaluatedDate,
            List<ProvisionRelation> relations,
            List<DateRule> approvedRules,
            List<UUID> appliedRuleIds,
            Map<UUID, RelationAuditRecord> relationsEvaluated
    ) {
        UUID targetVersionId = target.getId();
        UUID targetProvisionId = provisionIdOf(target);

        for (ProvisionRelation rel : relations) {
            if (rel == null || !isSupersedingRelation(rel.getRelationType())) {
                continue;
            }
            boolean targetsThisVersion = rel.getTargetVersion() != null
                    ? Objects.equals(rel.getTargetVersion().getId(), targetVersionId)
                    : (rel.getTargetProvision() != null && Objects.equals(rel.getTargetProvision().getId(), targetProvisionId));

            if (!targetsThisVersion) {
                continue;
            }

            UUID relKey = rel.getId() != null ? rel.getId() : UUID.randomUUID();
            relationsEvaluated.putIfAbsent(relKey, new RelationAuditRecord(
                    rel.getId(),
                    rel.getRelationType(),
                    rel.getVerificationStatus(),
                    rel.getSourceVersion() != null ? rel.getSourceVersion().getId() : null,
                    rel.getTargetVersion() != null ? rel.getTargetVersion().getId() : null
            ));

            if (rel.getVerificationStatus() != VerificationStatus.VERIFIED) {
                return new VersionDecision(
                        targetVersionId, targetProvisionId, false, true,
                        VersionExclusionReason.UNVERIFIED_PROVISION_RELATION,
                        "ProvisionRelation " + rel.getId() + " (" + rel.getRelationType()
                                + ") has verificationStatus=" + rel.getVerificationStatus()
                                + "; cannot establish definitive supersession or repeal.",
                        appliedRuleIds
                );
            }

            if (rel.getSourceVersion() == null) {
                return new VersionDecision(
                        targetVersionId, targetProvisionId, false, true,
                        VersionExclusionReason.UNREVIEWED_TEMPORAL_RULE,
                        "Superseding relation " + rel.getRelationType() + " lacks sourceVersion effective date.",
                        appliedRuleIds
                );
            }

            if (rel.getSourceVersion().getVerificationStatus() != VerificationStatus.VERIFIED) {
                return new VersionDecision(
                        targetVersionId, targetProvisionId, false, true,
                        VersionExclusionReason.UNVERIFIED_PROVISION_VERSION,
                        "Superseding sourceVersion " + rel.getSourceVersion().getId() + " is not VERIFIED.",
                        appliedRuleIds
                );
            }

            LocalDate sourceEffective = resolveSourceEffectiveDate(rel.getSourceVersion(), evaluatedDateRole, approvedRules);
            if (sourceEffective == null) {
                return new VersionDecision(
                        targetVersionId, targetProvisionId, false, true,
                        VersionExclusionReason.UNKNOWN_VALID_TO,
                        "Superseding version " + rel.getSourceVersion().getId() + " has an unknown effective date.",
                        appliedRuleIds
                );
            }

            if (!evaluatedDate.isBefore(sourceEffective)) {
                VersionExclusionReason reason = rel.getRelationType() == ProvisionRelationType.REPEALS
                        ? VersionExclusionReason.REPEALED
                        : VersionExclusionReason.SUPERSEDED_OR_AMENDED;
                return new VersionDecision(
                        targetVersionId, targetProvisionId, false, false,
                        reason,
                        "Target version affected by " + rel.getRelationType() + " effective on " + sourceEffective,
                        appliedRuleIds
                );
            }
        }
        return null;
    }

    private LocalDate resolveSourceEffectiveDate(
            ProvisionVersion sourceVersion,
            DateRole evaluatedDateRole,
            List<DateRule> approvedRules
    ) {
        for (DateRule rule : approvedRules) {
            if (rule.getProvisionVersion() != null
                    && Objects.equals(rule.getProvisionVersion().getId(), sourceVersion.getId())
                    && hasValidApprovalMetadata(rule)
                    && rule.getDateRole() != null
                    && isDateRoleCompatible(rule, evaluatedDateRole)
                    && rule.getEffectiveDate() != null
                    && (rule.getRuleType() == DateRuleType.COMMENCEMENT
                        || rule.getRuleType() == DateRuleType.AMENDMENT_EFFECTIVE
                        || rule.getRuleType() == DateRuleType.REPEAL)) {
                return rule.getEffectiveDate();
            }
        }
        return sourceVersion.getValidFrom();
    }

    private boolean hasValidApprovalMetadata(DateRule rule) {
        return rule.getReviewedBy() != null
                && !rule.getReviewedBy().isBlank()
                && rule.getReviewedAt() != null;
    }

    private boolean isDateRoleCompatible(DateRule rule, DateRole evaluatedDateRole) {
        DateRole ruleRole = rule.getDateRole();
        if (ruleRole == null || ruleRole == DateRole.PUBLICATION_DATE) {
            return false;
        }
        if (ruleRole.isCaseEventRole()) {
            return ruleRole == evaluatedDateRole;
        }
        return switch (rule.getRuleType()) {
            case COMMENCEMENT -> ruleRole == DateRole.COMMENCEMENT_EFFECTIVE_DATE;
            case AMENDMENT_EFFECTIVE -> ruleRole == DateRole.AMENDMENT_DATE;
            case REPEAL -> ruleRole == DateRole.REPEAL_DATE;
            case SUNSET, TRANSITION_CUTOFF -> ruleRole == DateRole.COMMENCEMENT_EFFECTIVE_DATE
                    || ruleRole == DateRole.AMENDMENT_DATE
                    || ruleRole == DateRole.REPEAL_DATE;
            case JUDGMENT_DATE -> false;
        };
    }

    private boolean isSupersedingRelation(ProvisionRelationType type) {
        return type == ProvisionRelationType.REPEALS
                || type == ProvisionRelationType.REPLACES
                || type == ProvisionRelationType.AMENDS
                || type == ProvisionRelationType.SUBSTITUTES;
    }

    private List<RuleConflict> detectApprovedRuleConflicts(List<DateRule> approvedRules) {
        Map<RuleGroupKey, List<DateRule>> grouped = new LinkedHashMap<>();
        for (DateRule rule : approvedRules) {
            UUID scopeId = rule.getProvisionVersion() != null ? rule.getProvisionVersion().getId()
                    : (rule.getProvision() != null ? rule.getProvision().getId()
                    : (rule.getInstrument() != null ? rule.getInstrument().getId() : null));
            DateRole role = rule.getDateRole() != null
                    ? rule.getDateRole()
                    : DateRole.fromRuleType(rule.getRuleType()).orElse(null);
            RuleGroupKey key = new RuleGroupKey(scopeId, rule.getRuleType(), role);
            grouped.computeIfAbsent(key, k -> new ArrayList<>()).add(rule);
        }

        List<RuleConflict> conflicts = new ArrayList<>();
        for (Map.Entry<RuleGroupKey, List<DateRule>> entry : grouped.entrySet()) {
            List<DateRule> group = entry.getValue();
            if (group.size() < 2) {
                continue;
            }
            Set<LocalDate> distinctStarts = new LinkedHashSet<>();
            Set<LocalDate> distinctEnds = new LinkedHashSet<>();
            for (DateRule r : group) {
                distinctStarts.add(r.getEffectiveDate());
                distinctEnds.add(r.getEffectiveTo());
            }
            if (distinctStarts.size() > 1 || distinctEnds.size() > 1) {
                RuleGroupKey k = entry.getKey();
                conflicts.add(new RuleConflict(
                        k.scopeId(),
                        k.ruleType(),
                        k.dateRole(),
                        group.stream().map(DateRule::getId).toList(),
                        "Conflicting effective dates among APPROVED rules for scope=" + k.scopeId()
                                + " ruleType=" + k.ruleType() + " dateRole=" + k.dateRole()
                ));
            }
        }
        return conflicts;
    }

    private DateResolution resolveEvaluationDate(StructuredQueryFacts facts, DateRole preferredRole) {
        if (facts == null) {
            return new DateResolution(preferredRole, null, null, "No query facts provided; verified applicability date is required.");
        }
        if (preferredRole != null) {
            Optional<LocalDate> verified = facts.getVerifiedDate(preferredRole);
            return verified.map(d -> new DateResolution(preferredRole, d, facts.dateFacts().get(preferredRole).source(), null))
                    .orElseGet(() -> new DateResolution(
                            preferredRole, null, null,
                            "Verified date for role " + preferredRole + " is missing."
                    ));
        }

        Optional<LocalDate> queryRef = facts.getVerifiedDate(DateRole.QUERY_REFERENCE_DATE);
        if (queryRef.isPresent()) {
            return new DateResolution(
                    DateRole.QUERY_REFERENCE_DATE,
                    queryRef.get(),
                    facts.dateFacts().get(DateRole.QUERY_REFERENCE_DATE).source(),
                    null
            );
        }

        List<DatedFact> verifiedCaseDates = new ArrayList<>();
        for (DateRole role : CASE_EVENT_ROLES) {
            if (role == DateRole.QUERY_REFERENCE_DATE) {
                continue;
            }
            facts.getVerifiedDate(role).ifPresent(d -> verifiedCaseDates.add(facts.dateFacts().get(role)));
        }

        if (verifiedCaseDates.isEmpty()) {
            return new DateResolution(null, null, null, "No verified reference or case-event date is available.");
        }
        Set<LocalDate> distinctDates = verifiedCaseDates.stream()
                .map(DatedFact::date)
                .collect(java.util.stream.Collectors.toSet());
        if (distinctDates.size() > 1) {
            return new DateResolution(
                    null, null, null,
                    "Multiple distinct verified case dates provided (" + verifiedCaseDates.stream().map(f -> f.role().name()).toList()
                            + "); specify which DateRole governs applicability."
            );
        }
        DatedFact chosen = verifiedCaseDates.get(0);
        return new DateResolution(chosen.role(), chosen.date(), chosen.source(), null);
    }

    private TemporalOutcomeStatus determineOverallStatus(
            List<RuleConflict> conflicts,
            List<UUID> eligibleIds,
            List<UUID> uncertainIds
    ) {
        if (!conflicts.isEmpty()) {
            return TemporalOutcomeStatus.CONFLICT;
        }
        if (!uncertainIds.isEmpty()) {
            return TemporalOutcomeStatus.UNCERTAIN;
        }
        if (!eligibleIds.isEmpty()) {
            return TemporalOutcomeStatus.APPLICABLE_DETERMINED;
        }
        return TemporalOutcomeStatus.NO_APPLICABLE_VERSION;
    }

    private List<DateRule> rulesForVersion(
            List<DateRule> rules,
            UUID versionId,
            UUID provisionId,
            UUID instrumentId
    ) {
        return rules.stream()
                .filter(r -> (r.getProvisionVersion() != null && Objects.equals(r.getProvisionVersion().getId(), versionId))
                        || (r.getProvisionVersion() == null && r.getProvision() != null && Objects.equals(r.getProvision().getId(), provisionId))
                        || (r.getProvisionVersion() == null && r.getProvision() == null && r.getInstrument() != null
                                && Objects.equals(r.getInstrument().getId(), instrumentId)))
                .toList();
    }

    private boolean isScopeConflicted(Set<UUID> conflictedScopes, UUID versionId, UUID provisionId, UUID instrumentId) {
        return (versionId != null && conflictedScopes.contains(versionId))
                || (provisionId != null && conflictedScopes.contains(provisionId))
                || (instrumentId != null && conflictedScopes.contains(instrumentId));
    }

    private UUID provisionIdOf(ProvisionVersion v) {
        return v.getProvision() != null ? v.getProvision().getId() : null;
    }

    private UUID instrumentIdOf(ProvisionVersion v) {
        return v.getInstrument() != null ? v.getInstrument().getId() : null;
    }

    private record RuleGroupKey(UUID scopeId, DateRuleType ruleType, DateRole dateRole) {
    }

    private record DateResolution(DateRole role, LocalDate date, FactSource source, String missingReason) {
    }
}
