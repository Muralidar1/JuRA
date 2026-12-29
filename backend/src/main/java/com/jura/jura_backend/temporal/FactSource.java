package com.jura.jura_backend.temporal;

/**
 * Provenance of a structured fact extracted for temporal legal reasoning.
 * MODEL_SUGGESTED facts must never be silently promoted to verified facts.
 */
public enum FactSource {
    USER_PROVIDED,
    SYSTEM_DERIVED,
    MODEL_SUGGESTED
}
