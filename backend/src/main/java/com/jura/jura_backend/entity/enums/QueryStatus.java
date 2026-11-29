package com.jura.jura_backend.entity.enums;

public enum QueryStatus {
    PENDING,
    PROCESSING,
    ANSWERED,
    PARTIAL,
    NEEDS_FACTS,
    CONFLICT,
    INSUFFICIENT_EVIDENCE,
    OUT_OF_SCOPE,
    ANSWER_WITHHELD,
    FAILED
}
