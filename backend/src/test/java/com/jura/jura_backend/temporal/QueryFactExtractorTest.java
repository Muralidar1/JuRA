package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DateRuleType;
import org.junit.jupiter.api.Test;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class QueryFactExtractorTest {

    private final QueryFactExtractor extractor = new QueryFactExtractor();

    @Test
    void preservesDistinctDateRolesAndUserProvenance() {
        LocalDate txDate = LocalDate.of(2020, 3, 15);
        LocalDate filingDate = LocalDate.of(2021, 1, 10);

        StructuredQueryFacts facts = extractor.extract(
                "Complaint filed after defective purchase",
                Map.of(
                        DateRole.TRANSACTION_DATE, txDate,
                        DateRole.FILING_DATE, filingDate
                ),
                "Consumer Complaint",
                "India",
                List.of()
        );

        assertThat(facts.getVerifiedDate(DateRole.TRANSACTION_DATE)).contains(txDate);
        assertThat(facts.getVerifiedDate(DateRole.FILING_DATE)).contains(filingDate);
        assertThat(facts.getVerifiedDate(DateRole.CAUSE_OF_ACTION_DATE)).isEmpty();
        assertThat(facts.proceedingType().source()).isEqualTo(FactSource.USER_PROVIDED);
        assertThat(facts.proceedingType().verified()).isTrue();
        assertThat(facts.jurisdiction().value()).isEqualTo("India");
        assertThat(facts.missingFacts()).isEmpty();
    }

    @Test
    void modelSuggestedFactsAreNeverMarkedVerifiedAndDoNotOverwriteUserFacts() {
        LocalDate userTxDate = LocalDate.of(2020, 5, 1);
        LocalDate modelTxDate = LocalDate.of(2019, 1, 1);
        LocalDate modelFilingDate = LocalDate.of(2021, 6, 1);

        StructuredQueryFacts facts = extractor.extract(
                "Transaction occurred on 2018-02-02 and was filed on 2021-06-01.",
                Map.of(DateRole.TRANSACTION_DATE, userTxDate),
                null,
                null,
                List.of(
                        DatedFact.modelSuggested(DateRole.TRANSACTION_DATE, modelTxDate, "2019-01-01", "LLM guess"),
                        DatedFact.modelSuggested(DateRole.FILING_DATE, modelFilingDate, "2021-06-01", "LLM guess")
                )
        );

        assertThat(facts.getVerifiedDate(DateRole.TRANSACTION_DATE)).contains(userTxDate);
        assertThat(facts.getVerifiedDate(DateRole.FILING_DATE)).isEmpty();
        assertThat(facts.getCandidateFact(DateRole.FILING_DATE))
                .isPresent()
                .get()
                .satisfies(f -> {
                    assertThat(f.source()).isEqualTo(FactSource.MODEL_SUGGESTED);
                    assertThat(f.verified()).isFalse();
                    assertThat(f.date()).isEqualTo(modelFilingDate);
                });
        assertThat(facts.hasUnverifiedModelSuggestedDates()).isTrue();
    }

    @Test
    void rejectsAttemptToMarkModelSuggestedFactAsVerified() {
        assertThatThrownBy(() -> new DatedFact(
                DateRole.TRANSACTION_DATE,
                LocalDate.of(2020, 1, 1),
                FactSource.MODEL_SUGGESTED,
                true,
                "2020-01-01",
                "invalid"
        )).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void recordsMissingTemporalFactWhenQueryHasTemporalIntentWithoutVerifiedDate() {
        StructuredQueryFacts facts = extractor.extract(
                "Which version was applicable to a transaction on 2020-04-01?",
                Map.of(),
                null,
                null,
                List.of()
        );

        assertThat(facts.hasAnyVerifiedCaseDate()).isFalse();
        assertThat(facts.getCandidateFact(DateRole.TRANSACTION_DATE))
                .isPresent()
                .get()
                .satisfies(f -> assertThat(f.verified()).isFalse());
        assertThat(facts.missingFacts()).isNotEmpty();
    }

    @Test
    void dateRoleEnumDistinguishesCaseAndInstrumentCategories() {
        assertThat(DateRole.TRANSACTION_DATE.isCaseEventRole()).isTrue();
        assertThat(DateRole.COMMENCEMENT_EFFECTIVE_DATE.isLegalInstrumentRole()).isTrue();
        assertThat(DateRole.fromRuleType(DateRuleType.COMMENCEMENT)).contains(DateRole.COMMENCEMENT_EFFECTIVE_DATE);
        assertThat(DateRole.fromRuleType(DateRuleType.TRANSITION_CUTOFF)).isEmpty();
    }
}
