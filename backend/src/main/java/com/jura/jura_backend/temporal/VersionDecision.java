package com.jura.jura_backend.temporal;

import java.util.List;
import java.util.UUID;

/**
 * Per-version temporal evaluation decision.
 */
public record VersionDecision(
        UUID provisionVersionId,
        UUID provisionId,
        boolean eligible,
        boolean uncertain,
        VersionExclusionReason exclusionReason,
        String detail,
        List<UUID> appliedRuleIds
) {
    public VersionDecision {
        appliedRuleIds = appliedRuleIds == null ? List.of() : List.copyOf(appliedRuleIds);
    }
}
