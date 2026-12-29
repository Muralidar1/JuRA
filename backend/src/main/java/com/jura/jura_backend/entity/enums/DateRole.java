package com.jura.jura_backend.entity.enums;

import java.util.Optional;

/**
 * Distinct, non-interchangeable temporal date roles in legal reasoning.
 * Case/event dates (such as TRANSACTION_DATE or FILING_DATE) must never be
 * conflated with legal-instrument dates (such as PUBLICATION_DATE or COMMENCEMENT_EFFECTIVE_DATE).
 */
public enum DateRole {
    TRANSACTION_DATE(Category.CASE_EVENT),
    CAUSE_OF_ACTION_DATE(Category.CASE_EVENT),
    FILING_DATE(Category.CASE_EVENT),
    PROCEEDINGS_COMMENCEMENT_DATE(Category.CASE_EVENT),
    QUERY_REFERENCE_DATE(Category.CASE_EVENT),

    AMENDMENT_DATE(Category.LEGAL_INSTRUMENT),
    PUBLICATION_DATE(Category.LEGAL_INSTRUMENT),
    COMMENCEMENT_EFFECTIVE_DATE(Category.LEGAL_INSTRUMENT),
    REPEAL_DATE(Category.LEGAL_INSTRUMENT);

    public enum Category {
        CASE_EVENT,
        LEGAL_INSTRUMENT
    }

    private final Category category;

    DateRole(Category category) {
        this.category = category;
    }

    public Category getCategory() {
        return category;
    }

    public boolean isCaseEventRole() {
        return category == Category.CASE_EVENT;
    }

    public boolean isLegalInstrumentRole() {
        return category == Category.LEGAL_INSTRUMENT;
    }

    /**
     * Maps only unambiguous instrument DateRuleType values to their DateRole.
     * Returns empty for rule types that require explicit role metadata.
     */
    public static Optional<DateRole> fromRuleType(DateRuleType ruleType) {
        if (ruleType == null) {
            return Optional.empty();
        }
        return switch (ruleType) {
            case COMMENCEMENT -> Optional.of(COMMENCEMENT_EFFECTIVE_DATE);
            case AMENDMENT_EFFECTIVE -> Optional.of(AMENDMENT_DATE);
            case REPEAL -> Optional.of(REPEAL_DATE);
            case SUNSET, TRANSITION_CUTOFF, JUDGMENT_DATE -> Optional.empty();
        };
    }
}
