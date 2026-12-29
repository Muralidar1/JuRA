package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DateRuleType;

import java.util.List;
import java.util.UUID;

/**
 * Represents conflicting APPROVED temporal rules for the same legal scope and rule/date role.
 */
public record RuleConflict(
        UUID scopeId,
        DateRuleType ruleType,
        DateRole dateRole,
        List<UUID> conflictingRuleIds,
        String description
) {
    public RuleConflict {
        conflictingRuleIds = conflictingRuleIds == null ? List.of() : List.copyOf(conflictingRuleIds);
    }
}
