package com.jura.jura_backend.temporal;

import com.jura.jura_backend.entity.DateRule;
import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.Provision;
import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.SourceDocument;
import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DateRuleType;
import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.ProvisionRelationType;
import com.jura.jura_backend.entity.enums.TemporalRuleReviewStatus;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Phase 7.5: Explicit boundary-condition verification for temporal applicability.
 */
class TemporalBoundaryConditionsTest {

    private final TemporalRuleEngine engine = new TemporalRuleEngine();
    private final Instrument instrument = Instrument.builder().id(UUID.randomUUID()).title("CPA 2019").build();
    private final Provision provision = Provision.builder().id(UUID.randomUUID()).instrument(instrument).build();
    private final SourceDocument sourceDoc = SourceDocument.builder().id(UUID.randomUUID()).build();

    @Test
    void commencementBoundaries_beforeExactAndAfter() {
        LocalDate commencement = LocalDate.of(2020, 7, 20);
        ProvisionVersion v1 = version(1, commencement, null, true);
        DateRule commencementRule = approvedRule(v1, DateRuleType.COMMENCEMENT, commencement, null);

        // Date immediately before commencement -> excluded
        TemporalEvaluationResult before = engine.evaluate(
                facts(DateRole.QUERY_REFERENCE_DATE, commencement.minusDays(1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1), List.of(commencementRule), List.of()
        );
        assertThat(before.status()).isEqualTo(TemporalOutcomeStatus.NO_APPLICABLE_VERSION);
        assertThat(before.eligibleProvisionVersionIds()).isEmpty();
        assertThat(before.decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.BEFORE_COMMENCEMENT);

        // Exact commencement date -> included
        TemporalEvaluationResult exact = engine.evaluate(
                facts(DateRole.QUERY_REFERENCE_DATE, commencement),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1), List.of(commencementRule), List.of()
        );
        assertThat(exact.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(exact.eligibleProvisionVersionIds()).containsExactly(v1.getId());

        // Date immediately after commencement -> included
        TemporalEvaluationResult after = engine.evaluate(
                facts(DateRole.QUERY_REFERENCE_DATE, commencement.plusDays(1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1), List.of(commencementRule), List.of()
        );
        assertThat(after.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(after.eligibleProvisionVersionIds()).containsExactly(v1.getId());
    }

    @Test
    void amendmentBoundaries_beforeExactAndAfter() {
        LocalDate initialStart = LocalDate.of(2020, 7, 20);
        LocalDate amendmentDate = LocalDate.of(2022, 4, 1);

        ProvisionVersion v1 = version(1, initialStart, null, true);
        ProvisionVersion v2 = version(2, amendmentDate, null, true);
        DateRule amendmentRule = approvedRule(v2, DateRuleType.AMENDMENT_EFFECTIVE, amendmentDate, null);
        ProvisionRelation amends = ProvisionRelation.builder()
                .id(UUID.randomUUID())
                .sourceProvision(provision)
                .targetProvision(provision)
                .sourceVersion(v2)
                .targetVersion(v1)
                .relationType(ProvisionRelationType.AMENDS)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        // Date immediately before amendment -> v1 applies, v2 excluded
        TemporalEvaluationResult before = engine.evaluate(
                facts(DateRole.TRANSACTION_DATE, amendmentDate.minusDays(1)),
                DateRole.TRANSACTION_DATE,
                List.of(v1, v2), List.of(amendmentRule), List.of(amends)
        );
        assertThat(before.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(before.eligibleProvisionVersionIds()).containsExactly(v1.getId());
        assertThat(before.excludedProvisionVersionIds()).containsExactly(v2.getId());

        // Exact amendment date -> v2 applies, v1 superseded
        TemporalEvaluationResult exact = engine.evaluate(
                facts(DateRole.TRANSACTION_DATE, amendmentDate),
                DateRole.TRANSACTION_DATE,
                List.of(v1, v2), List.of(amendmentRule), List.of(amends)
        );
        assertThat(exact.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(exact.eligibleProvisionVersionIds()).containsExactly(v2.getId());
        assertThat(exact.excludedProvisionVersionIds()).containsExactly(v1.getId());

        // Date after amendment -> v2 applies, v1 superseded
        TemporalEvaluationResult after = engine.evaluate(
                facts(DateRole.TRANSACTION_DATE, amendmentDate.plusDays(1)),
                DateRole.TRANSACTION_DATE,
                List.of(v1, v2), List.of(amendmentRule), List.of(amends)
        );
        assertThat(after.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(after.eligibleProvisionVersionIds()).containsExactly(v2.getId());
        assertThat(after.excludedProvisionVersionIds()).containsExactly(v1.getId());
    }

    @Test
    void openEndedValidity_isIncludedWhenIsOpenEndedTrue() {
        LocalDate start = LocalDate.of(2020, 7, 20);
        ProvisionVersion openEnded = version(1, start, null, true);

        TemporalEvaluationResult result = engine.evaluate(
                facts(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2030, 1, 1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(openEnded), List.of(), List.of()
        );
        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(result.eligibleProvisionVersionIds()).containsExactly(openEnded.getId());
    }

    @Test
    void unknownValidityDates_areNeverAssumedApplicable() {
        ProvisionVersion unknownStart = version(1, null, LocalDate.of(2025, 1, 1), false);
        ProvisionVersion unknownEnd = version(2, LocalDate.of(2020, 1, 1), null, false);

        TemporalEvaluationResult result = engine.evaluate(
                facts(DateRole.FILING_DATE, LocalDate.of(2022, 6, 1)),
                DateRole.FILING_DATE,
                List.of(unknownStart, unknownEnd), List.of(), List.of()
        );
        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.UNCERTAIN);
        assertThat(result.eligibleProvisionVersionIds()).isEmpty();
        assertThat(result.uncertainProvisionVersionIds()).containsExactlyInAnyOrder(unknownStart.getId(), unknownEnd.getId());
    }

    @Test
    void conflictingDateRules_returnsConflictAndBlocksConfirmation() {
        ProvisionVersion v1 = version(1, LocalDate.of(2020, 7, 20), null, true);
        DateRule r1 = approvedRule(v1, DateRuleType.COMMENCEMENT, LocalDate.of(2020, 7, 20), null);
        DateRule r2 = approvedRule(v1, DateRuleType.COMMENCEMENT, LocalDate.of(2020, 7, 24), null);

        TemporalEvaluationResult result = engine.evaluate(
                facts(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2021, 1, 1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1), List.of(r1, r2), List.of()
        );
        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.CONFLICT);
        assertThat(result.conflicts()).hasSize(1);
        assertThat(result.eligibleProvisionVersionIds()).isEmpty();
    }

    private ProvisionVersion version(int number, LocalDate validFrom, LocalDate validTo, boolean openEnded) {
        return ProvisionVersion.builder()
                .id(UUID.randomUUID())
                .provision(provision)
                .instrument(instrument)
                .sourceDocument(sourceDoc)
                .versionNumber(number)
                .contentText("Provision v" + number)
                .validFrom(validFrom)
                .validTo(validTo)
                .isOpenEnded(openEnded)
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();
    }

    private DateRule approvedRule(ProvisionVersion version, DateRuleType type, LocalDate effectiveDate, LocalDate effectiveTo) {
        return DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(version)
                .sourceDocument(sourceDoc)
                .ruleType(type)
                .dateRole(DateRole.fromRuleType(type).orElse(null))
                .effectiveDate(effectiveDate)
                .effectiveTo(effectiveTo)
                .description("Approved boundary rule")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("legal-reviewer")
                .reviewedAt(Instant.now())
                .build();
    }

    private StructuredQueryFacts facts(DateRole role, LocalDate date) {
        return new StructuredQueryFacts(
                Map.of(role, DatedFact.userProvided(role, date, date.toString())),
                null,
                null,
                List.of()
        );
    }
}
