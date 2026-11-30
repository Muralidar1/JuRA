package com.jura.jura_backend.entity.enums;

/**
 * Legal domain expert review status for temporal rules.
 * Only APPROVED rules may establish definitive legal applicability.
 */
public enum TemporalRuleReviewStatus {
    REVIEW_PENDING,
    APPROVED,
    REJECTED
}
