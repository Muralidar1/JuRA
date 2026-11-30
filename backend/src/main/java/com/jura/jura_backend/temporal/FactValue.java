package com.jura.jura_backend.temporal;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.Objects;

/**
 * A non-date structured query fact (e.g., proceedingType or jurisdiction) with provenance.
 * Note: {@code verified} indicates eligibility for deterministic evaluation, not independent
 * documentary verification.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record FactValue(
        String value,
        FactSource source,
        boolean verified,
        String note
) {
    public FactValue {
        Objects.requireNonNull(source, "source must not be null");
        if (source == FactSource.MODEL_SUGGESTED && verified) {
            throw new IllegalArgumentException(
                    "Model-suggested facts must never be silently converted into verified facts");
        }
    }

    public static FactValue userProvided(String value) {
        return new FactValue(value, FactSource.USER_PROVIDED, value != null && !value.isBlank(), null);
    }

    public static FactValue systemDerived(String value, String note) {
        return new FactValue(value, FactSource.SYSTEM_DERIVED, value != null && !value.isBlank(), note);
    }

    public static FactValue modelSuggested(String value, String note) {
        return new FactValue(value, FactSource.MODEL_SUGGESTED, false, note);
    }

    @JsonProperty(value = "independentlyVerified", access = JsonProperty.Access.READ_ONLY)
    public boolean isIndependentlyVerified() {
        return false;
    }
}
