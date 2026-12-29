package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.enums.DateRole;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Deterministic extractor for structured legal query facts.
 * Preserves fact provenance (USER_PROVIDED, SYSTEM_DERIVED, MODEL_SUGGESTED)
 * and never promotes unverified/model-suggested dates to verified facts.
 */
@Service
public class QueryFactExtractor {

    private static final Pattern ISO_DATE_PATTERN = Pattern.compile("\\b(\\d{4}-\\d{2}-\\d{2})\\b");
    private static final Pattern TEMPORAL_INTENT_PATTERN = Pattern.compile(
            "(?i)\\b(applicable|in force|valid|amended|amendment|repealed|repeal|"
                    + "before|after|prior to|transaction|cause of action|filed|filing|proceedings|"
                    + "commenced|commencement|19\\d{2}|20\\d{2})\\b");

    public StructuredQueryFacts extract(
            String queryText,
            Map<DateRole, LocalDate> userProvidedDates,
            String userProceedingType,
            String userJurisdiction,
            List<DatedFact> modelSuggestedFacts
    ) {
        Map<DateRole, DatedFact> dateFacts = new EnumMap<>(DateRole.class);

        if (userProvidedDates != null) {
            userProvidedDates.forEach((role, date) -> {
                if (role != null && date != null) {
                    dateFacts.put(role, DatedFact.userProvided(role, date, date.toString()));
                }
            });
        }

        if (modelSuggestedFacts != null) {
            for (DatedFact candidate : modelSuggestedFacts) {
                if (candidate == null || candidate.role() == null) {
                    continue;
                }
                // Never overwrite a verified fact with a model-suggested candidate.
                dateFacts.putIfAbsent(
                        candidate.role(),
                        DatedFact.modelSuggested(
                                candidate.role(),
                                candidate.date(),
                                candidate.rawText(),
                                candidate.note() != null ? candidate.note() : "Model-suggested candidate fact"
                        )
                );
            }
        }

        if (queryText != null && !queryText.isBlank()) {
            extractCandidateDatesFromText(queryText, dateFacts);
        }

        FactValue proceedingFact = (userProceedingType != null && !userProceedingType.isBlank())
                ? FactValue.userProvided(userProceedingType.trim())
                : null;
        FactValue jurisdictionFact = (userJurisdiction != null && !userJurisdiction.isBlank())
                ? FactValue.userProvided(userJurisdiction.trim())
                : null;

        Set<String> missingFacts = new LinkedHashSet<>();
        boolean hasVerifiedCaseDate = dateFacts.values().stream()
                .anyMatch(f -> f.verified() && f.role().isCaseEventRole() && f.date() != null);

        if (!hasVerifiedCaseDate && (queryText == null || TEMPORAL_INTENT_PATTERN.matcher(queryText).find())) {
            missingFacts.add("Verified reference/event date (e.g., QUERY_REFERENCE_DATE, TRANSACTION_DATE, CAUSE_OF_ACTION_DATE, or FILING_DATE)");
        }

        return new StructuredQueryFacts(dateFacts, proceedingFact, jurisdictionFact, new ArrayList<>(missingFacts));
    }

    private void extractCandidateDatesFromText(String queryText, Map<DateRole, DatedFact> dateFacts) {
        Matcher matcher = ISO_DATE_PATTERN.matcher(queryText);
        while (matcher.find()) {
            String rawDate = matcher.group(1);
            LocalDate parsed;
            try {
                parsed = LocalDate.parse(rawDate);
            } catch (DateTimeParseException ex) {
                continue;
            }
            String contextWindow = queryText.substring(
                    Math.max(0, matcher.start() - 40),
                    Math.min(queryText.length(), matcher.end() + 20)
            ).toLowerCase();

            DateRole inferredRole = inferRoleFromContext(contextWindow);
            // Prose-extracted dates are unverified candidates until explicitly confirmed by the user.
            dateFacts.putIfAbsent(
                    inferredRole,
                    DatedFact.modelSuggested(
                            inferredRole,
                            parsed,
                            rawDate,
                            "Extracted from query text; requires user confirmation before legal reliance"
                    )
            );
        }
    }

    private DateRole inferRoleFromContext(String contextLower) {
        if (contextLower.contains("transaction") || contextLower.contains("purchase") || contextLower.contains("bought")) {
            return DateRole.TRANSACTION_DATE;
        }
        if (contextLower.contains("cause of action") || contextLower.contains("arose") || contextLower.contains("dispute")) {
            return DateRole.CAUSE_OF_ACTION_DATE;
        }
        if (contextLower.contains("filing") || contextLower.contains("filed")) {
            return DateRole.FILING_DATE;
        }
        if (contextLower.contains("proceedings") || contextLower.contains("commenced")) {
            return DateRole.PROCEEDINGS_COMMENCEMENT_DATE;
        }
        return DateRole.QUERY_REFERENCE_DATE;
    }
}
