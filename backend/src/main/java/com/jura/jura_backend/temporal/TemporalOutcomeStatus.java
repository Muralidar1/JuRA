package com.jura.jura_backend.temporal;

/**
 * Deterministic outcome status of temporal applicability evaluation.
 */
public enum TemporalOutcomeStatus {
    APPLICABLE_DETERMINED,
    NO_APPLICABLE_VERSION,
    NEEDS_FACTS,
    UNCERTAIN,
    CONFLICT
}
