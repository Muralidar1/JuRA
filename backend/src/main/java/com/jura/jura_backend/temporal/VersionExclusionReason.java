package com.jura.jura_backend.temporal;

/**
 * Explicit reason why a provision version was excluded or marked uncertain
 * during temporal applicability evaluation.
 */
public enum VersionExclusionReason {
    BEFORE_COMMENCEMENT,
    ON_OR_AFTER_END_DATE,
    SUPERSEDED_OR_AMENDED,
    REPEALED,
    UNKNOWN_VALID_FROM,
    UNKNOWN_VALID_TO,
    UNREVIEWED_TEMPORAL_RULE,
    INVALID_RULE_APPROVAL_METADATA,
    MISSING_RULE_DATE_ROLE,
    DATE_ROLE_MISMATCH,
    CONFLICTING_TEMPORAL_RULES,
    MISSING_APPLICABLE_DATE,
    UNVERIFIED_PROVISION_VERSION,
    UNVERIFIED_PROVISION_RELATION
}
