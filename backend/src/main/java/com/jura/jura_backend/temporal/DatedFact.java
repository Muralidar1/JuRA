package com.jura.jura_backend.temporal;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.jura.jura_backend.entity.enums.DateRole;

import java.time.LocalDate;
import java.util.Objects;

/**
 * A structured temporal date fact with explicit role and provenance.
 * Note: {@code verified} indicates the fact is confirmed/eligible for deterministic
 * temporal evaluation (USER_PROVIDED or SYSTEM_DERIVED), NOT that it has been
 * independently verified against documentary evidence.
 * Enforces the invariant that MODEL_SUGGESTED facts are never marked verified.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DatedFact(
        DateRole role,
        LocalDate date,
        FactSource source,
        boolean verified,
        String rawText,
        String note
) {
    public DatedFact {
        Objects.requireNonNull(role, "role must not be null");
        Objects.requireNonNull(source, "source must not be null");
        if (source == FactSource.MODEL_SUGGESTED && verified) {
            throw new IllegalArgumentException(
                    "Model-suggested date facts must never be silently converted into verified facts");
        }
        if (verified && date == null) {
            throw new IllegalArgumentException("A verified DatedFact must have a non-null date");
        }
    }

    public static DatedFact userProvided(DateRole role, LocalDate date, String rawText) {
        return new DatedFact(role, date, FactSource.USER_PROVIDED, date != null, rawText, null);
    }

    public static DatedFact systemDerived(DateRole role, LocalDate date, String note) {
        return new DatedFact(role, date, FactSource.SYSTEM_DERIVED, date != null, null, note);
    }

    public static DatedFact modelSuggested(DateRole role, LocalDate date, String rawText, String note) {
        return new DatedFact(role, date, FactSource.MODEL_SUGGESTED, false, rawText, note);
    }

    /**
     * Explicit trust distinction: query-supplied and system-derived date facts are not
     * independently verified against documentary evidence.
     */
    @JsonProperty(value = "independentlyVerified", access = JsonProperty.Access.READ_ONLY)
    public boolean isIndependentlyVerified() {
        return false;
    }
}
