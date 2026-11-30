package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.enums.DateRole;

import java.time.LocalDate;
import java.util.Collections;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * Immutable container of structured temporal and contextual facts for a legal query.
 */
public record StructuredQueryFacts(
        Map<DateRole, DatedFact> dateFacts,
        FactValue proceedingType,
        FactValue jurisdiction,
        List<String> missingFacts
) {
    public StructuredQueryFacts {
        dateFacts = dateFacts == null
                ? Map.of()
                : Collections.unmodifiableMap(new EnumMap<>(dateFacts));
        missingFacts = missingFacts == null
                ? List.of()
                : List.copyOf(missingFacts);
    }

    public Optional<LocalDate> getVerifiedDate(DateRole role) {
        if (role == null) {
            return Optional.empty();
        }
        DatedFact fact = dateFacts.get(role);
        if (fact == null || !fact.verified() || fact.source() == FactSource.MODEL_SUGGESTED) {
            return Optional.empty();
        }
        return Optional.ofNullable(fact.date());
    }

    public Optional<DatedFact> getCandidateFact(DateRole role) {
        return role == null ? Optional.empty() : Optional.ofNullable(dateFacts.get(role));
    }

    public boolean hasUnverifiedModelSuggestedDates() {
        return dateFacts.values().stream()
                .anyMatch(f -> f.source() == FactSource.MODEL_SUGGESTED && !f.verified());
    }

    public boolean hasAnyVerifiedCaseDate() {
        return dateFacts.values().stream()
                .anyMatch(f -> f.verified()
                        && f.source() != FactSource.MODEL_SUGGESTED
                        && f.role().isCaseEventRole()
                        && f.date() != null);
    }
}
