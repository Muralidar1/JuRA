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
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class TemporalRuleEngineTest {

    private final TemporalRuleEngine engine = new TemporalRuleEngine();
    private final Instrument instrument = Instrument.builder().id(UUID.randomUUID()).title("CPA 2019").build();
    private final Provision provision = Provision.builder().id(UUID.randomUUID()).instrument(instrument).build();
    private final SourceDocument sourceDoc = SourceDocument.builder().id(UUID.randomUUID()).build();

    @Test
    void missingReferenceDateReturnsNeedsFactsWithoutUsingModelSuggestedOrSystemClock() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        StructuredQueryFacts facts = new StructuredQueryFacts(
                Map.of(DateRole.TRANSACTION_DATE, DatedFact.modelSuggested(
                        DateRole.TRANSACTION_DATE, LocalDate.of(2021, 1, 1), "2021-01-01", "unconfirmed"
                )),
                null,
                null,
                List.of()
        );

        TemporalEvaluationResult result = engine.evaluate(facts, null, List.of(v1), List.of(), List.of());

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.NEEDS_FACTS);
        assertThat(result.evaluatedDate()).isNull();
        assertThat(result.eligibleProvisionVersionIds()).isEmpty();
        assertThat(result.warnings()).anyMatch(w -> w.contains("model-suggested"));
    }

    @Test
    void multipleDistinctVerifiedCaseDatesWithoutPreferredRoleReturnsNeedsFacts() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        StructuredQueryFacts facts = new StructuredQueryFacts(
                Map.of(
                        DateRole.TRANSACTION_DATE, DatedFact.userProvided(DateRole.TRANSACTION_DATE, LocalDate.of(2020, 1, 1), "2020-01-01"),
                        DateRole.FILING_DATE, DatedFact.userProvided(DateRole.FILING_DATE, LocalDate.of(2021, 1, 1), "2021-01-01")
                ),
                null,
                null,
                List.of()
        );

        TemporalEvaluationResult result = engine.evaluate(facts, null, List.of(v1), List.of(), List.of());

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.NEEDS_FACTS);
        assertThat(result.missingFacts()).anyMatch(m -> m.contains("Multiple distinct verified case dates"));
    }

    @Test
    void enforcesHalfOpenIntervalAndOpenEndedFlag() {
        LocalDate start = LocalDate.of(2020, 7, 20);
        LocalDate end = LocalDate.of(2022, 1, 1);
        ProvisionVersion bounded = version(start, end, false);
        ProvisionVersion openEnded = version(end, null, true);

        TemporalEvaluationResult before = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, start.minusDays(1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(bounded, openEnded),
                List.of(),
                List.of()
        );
        assertThat(before.status()).isEqualTo(TemporalOutcomeStatus.NO_APPLICABLE_VERSION);
        assertThat(before.excludedProvisionVersionIds()).containsExactlyInAnyOrder(bounded.getId(), openEnded.getId());

        TemporalEvaluationResult onStart = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, start),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(bounded, openEnded),
                List.of(),
                List.of()
        );
        assertThat(onStart.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(onStart.eligibleProvisionVersionIds()).containsExactly(bounded.getId());

        TemporalEvaluationResult onEnd = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, end),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(bounded, openEnded),
                List.of(),
                List.of()
        );
        assertThat(onEnd.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(onEnd.eligibleProvisionVersionIds()).containsExactly(openEnded.getId());
    }

    @Test
    void unknownValidFromOrUnknownValidToReturnsUncertain() {
        ProvisionVersion unknownStart = version(null, LocalDate.of(2025, 1, 1), false);
        ProvisionVersion unknownEnd = version(LocalDate.of(2020, 1, 1), null, false);

        TemporalEvaluationResult result = engine.evaluate(
                factsFor(DateRole.TRANSACTION_DATE, LocalDate.of(2022, 6, 1)),
                DateRole.TRANSACTION_DATE,
                List.of(unknownStart, unknownEnd),
                List.of(),
                List.of()
        );

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.UNCERTAIN);
        assertThat(result.eligibleProvisionVersionIds()).isEmpty();
        assertThat(result.uncertainProvisionVersionIds()).containsExactlyInAnyOrder(unknownStart.getId(), unknownEnd.getId());
        assertThat(result.decisions()).extracting(VersionDecision::exclusionReason)
                .containsExactlyInAnyOrder(VersionExclusionReason.UNKNOWN_VALID_FROM, VersionExclusionReason.UNKNOWN_VALID_TO);
    }

    @Test
    void reviewPendingRulesDoNotEstablishDefinitiveApplicability() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        DateRule pendingRule = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.COMMENCEMENT_EFFECTIVE_DATE)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .description("Unreviewed commencement")
                .verificationStatus(VerificationStatus.PENDING_REVIEW)
                .reviewStatus(TemporalRuleReviewStatus.REVIEW_PENDING)
                .build();

        TemporalEvaluationResult result = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2021, 1, 1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1),
                List.of(pendingRule),
                List.of()
        );

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.UNCERTAIN);
        assertThat(result.eligibleProvisionVersionIds()).isEmpty();
        assertThat(result.decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.UNREVIEWED_TEMPORAL_RULE);
    }

    @Test
    void approvedRuleWithNullEffectiveDateReturnsUncertain() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        DateRule missingEffective = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.COMMENCEMENT_EFFECTIVE_DATE)
                .effectiveDate(null)
                .description("Approved rule missing effectiveDate")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("legal-reviewer")
                .reviewedAt(Instant.now())
                .build();

        TemporalEvaluationResult result = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2021, 1, 1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1),
                List.of(missingEffective),
                List.of()
        );

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.UNCERTAIN);
        assertThat(result.decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.UNKNOWN_VALID_FROM);
    }

    @Test
    void detectsConflictingApprovedDateRules() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        DateRule r1 = approvedRule(v1, DateRuleType.COMMENCEMENT, LocalDate.of(2020, 7, 20));
        DateRule r2 = approvedRule(v1, DateRuleType.COMMENCEMENT, LocalDate.of(2020, 7, 24));

        TemporalEvaluationResult result = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2021, 1, 1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(v1),
                List.of(r1, r2),
                List.of()
        );

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.CONFLICT);
        assertThat(result.conflicts()).hasSize(1);
        assertThat(result.eligibleProvisionVersionIds()).isEmpty();
    }

    @Test
    void handlesAmendmentsAndRepealsViaApprovedRulesAndRelations() {
        ProvisionVersion v1 = version(LocalDate.of(2019, 1, 1), null, true);
        ProvisionVersion v2 = version(LocalDate.of(2021, 1, 1), null, true);
        ProvisionRelation amends = ProvisionRelation.builder()
                .id(UUID.randomUUID())
                .sourceProvision(provision)
                .targetProvision(provision)
                .sourceVersion(v2)
                .targetVersion(v1)
                .relationType(ProvisionRelationType.AMENDS)
                .verificationStatus(VerificationStatus.VERIFIED)
                .build();

        TemporalEvaluationResult result = engine.evaluate(
                factsFor(DateRole.CAUSE_OF_ACTION_DATE, LocalDate.of(2021, 6, 1)),
                DateRole.CAUSE_OF_ACTION_DATE,
                List.of(v1, v2),
                List.of(approvedRule(v2, DateRuleType.AMENDMENT_EFFECTIVE, LocalDate.of(2021, 1, 1))),
                List.of(amends)
        );

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(result.eligibleProvisionVersionIds()).containsExactly(v2.getId());
        assertThat(result.excludedProvisionVersionIds()).containsExactly(v1.getId());
        assertThat(result.decisions().stream().filter(d -> d.provisionVersionId().equals(v1.getId())).findFirst())
                .isPresent()
                .get()
                .satisfies(d -> assertThat(d.exclusionReason()).isEqualTo(VersionExclusionReason.SUPERSEDED_OR_AMENDED));
    }

    @Test
    void enforcesProvisionVersionVerificationStatus() {
        LocalDate start = LocalDate.of(2020, 7, 20);
        ProvisionVersion verified = version(start, null, true, VerificationStatus.VERIFIED);
        ProvisionVersion pending = version(start, null, true, VerificationStatus.PENDING_REVIEW);
        ProvisionVersion rejected = version(start, null, true, VerificationStatus.REJECTED);
        ProvisionVersion missing = version(start, null, true, null);

        TemporalEvaluationResult res = engine.evaluate(
                factsFor(DateRole.QUERY_REFERENCE_DATE, LocalDate.of(2021, 1, 1)),
                DateRole.QUERY_REFERENCE_DATE,
                List.of(verified, pending, rejected, missing),
                List.of(),
                List.of()
        );

        assertThat(res.status()).isEqualTo(TemporalOutcomeStatus.UNCERTAIN);
        assertThat(res.eligibleProvisionVersionIds()).containsExactly(verified.getId());
        assertThat(res.uncertainProvisionVersionIds()).containsExactlyInAnyOrder(pending.getId(), rejected.getId(), missing.getId());
        assertThat(res.decisions().stream().filter(d -> !d.eligible()))
                .allMatch(d -> d.exclusionReason() == VersionExclusionReason.UNVERIFIED_PROVISION_VERSION);
    }

    @Test
    void enforcesProvisionRelationVerificationAcrossAllSupersedingTypes() {
        for (ProvisionRelationType relType : List.of(
                ProvisionRelationType.AMENDS,
                ProvisionRelationType.REPLACES,
                ProvisionRelationType.SUBSTITUTES,
                ProvisionRelationType.REPEALS
        )) {
            ProvisionVersion v1 = version(LocalDate.of(2019, 1, 1), null, true);
            ProvisionVersion v2 = version(LocalDate.of(2021, 1, 1), null, true);

            ProvisionRelation unverifiedRel = ProvisionRelation.builder()
                    .id(UUID.randomUUID())
                    .sourceProvision(provision)
                    .targetProvision(provision)
                    .sourceVersion(v2)
                    .targetVersion(v1)
                    .relationType(relType)
                    .verificationStatus(VerificationStatus.PENDING_REVIEW)
                    .build();

            TemporalEvaluationResult unverifiedRes = engine.evaluate(
                    factsFor(DateRole.TRANSACTION_DATE, LocalDate.of(2021, 6, 1)),
                    DateRole.TRANSACTION_DATE,
                    List.of(v1, v2),
                    List.of(),
                    List.of(unverifiedRel)
            );
            assertThat(unverifiedRes.status()).isEqualTo(TemporalOutcomeStatus.UNCERTAIN);
            assertThat(unverifiedRes.relationsEvaluated()).hasSize(1);
            assertThat(unverifiedRes.decisions().stream().filter(d -> d.provisionVersionId().equals(v1.getId())).findFirst())
                    .isPresent()
                    .get()
                    .satisfies(d -> assertThat(d.exclusionReason()).isEqualTo(VersionExclusionReason.UNVERIFIED_PROVISION_RELATION));

            ProvisionRelation verifiedRel = ProvisionRelation.builder()
                    .id(UUID.randomUUID())
                    .sourceProvision(provision)
                    .targetProvision(provision)
                    .sourceVersion(v2)
                    .targetVersion(v1)
                    .relationType(relType)
                    .verificationStatus(VerificationStatus.VERIFIED)
                    .build();

            TemporalEvaluationResult verifiedRes = engine.evaluate(
                    factsFor(DateRole.TRANSACTION_DATE, LocalDate.of(2021, 6, 1)),
                    DateRole.TRANSACTION_DATE,
                    List.of(v1, v2),
                    List.of(),
                    List.of(verifiedRel)
            );
            assertThat(verifiedRes.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
            assertThat(verifiedRes.eligibleProvisionVersionIds()).containsExactly(v2.getId());
            assertThat(verifiedRes.excludedProvisionVersionIds()).containsExactly(v1.getId());
        }
    }

    @Test
    void enforcesApprovedRuleMetadataAndDateRoleAlignment() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        LocalDate queryDate = LocalDate.of(2021, 1, 1);

        // Missing reviewer
        DateRule missingReviewer = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.COMMENCEMENT_EFFECTIVE_DATE)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .description("Missing reviewer")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedAt(Instant.now())
                .build();
        assertThatThrownBy(missingReviewer::validateApprovalIntegrity).isInstanceOf(IllegalStateException.class);
        assertThat(engine.evaluate(factsFor(DateRole.QUERY_REFERENCE_DATE, queryDate),
                DateRole.QUERY_REFERENCE_DATE, List.of(v1), List.of(missingReviewer), List.of())
                .decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.INVALID_RULE_APPROVAL_METADATA);

        // Blank reviewer
        DateRule blankReviewer = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.COMMENCEMENT_EFFECTIVE_DATE)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .description("Blank reviewer")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("   ")
                .reviewedAt(Instant.now())
                .build();
        assertThat(engine.evaluate(factsFor(DateRole.QUERY_REFERENCE_DATE, queryDate),
                DateRole.QUERY_REFERENCE_DATE, List.of(v1), List.of(blankReviewer), List.of())
                .decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.INVALID_RULE_APPROVAL_METADATA);

        // Missing timestamp
        DateRule missingTimestamp = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.COMMENCEMENT_EFFECTIVE_DATE)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .description("Missing timestamp")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("legal-reviewer")
                .build();
        assertThat(engine.evaluate(factsFor(DateRole.QUERY_REFERENCE_DATE, queryDate),
                DateRole.QUERY_REFERENCE_DATE, List.of(v1), List.of(missingTimestamp), List.of())
                .decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.INVALID_RULE_APPROVAL_METADATA);

        // REJECTED rule ignored
        DateRule rejectedRule = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.COMMENCEMENT_EFFECTIVE_DATE)
                .effectiveDate(LocalDate.of(2025, 1, 1))
                .description("Rejected rule")
                .verificationStatus(VerificationStatus.REJECTED)
                .reviewStatus(TemporalRuleReviewStatus.REJECTED)
                .build();
        assertThat(engine.evaluate(factsFor(DateRole.QUERY_REFERENCE_DATE, queryDate),
                DateRole.QUERY_REFERENCE_DATE, List.of(v1), List.of(rejectedRule), List.of())
                .status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);

        // Missing dateRole -> MISSING_RULE_DATE_ROLE
        DateRule missingRole = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(null)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .description("Missing role")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("legal-reviewer")
                .reviewedAt(Instant.now())
                .build();
        assertThat(engine.evaluate(factsFor(DateRole.QUERY_REFERENCE_DATE, queryDate),
                DateRole.QUERY_REFERENCE_DATE, List.of(v1), List.of(missingRole), List.of())
                .decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.MISSING_RULE_DATE_ROLE);

        // Mismatched dateRole (PUBLICATION_DATE cannot act as COMMENCEMENT) -> DATE_ROLE_MISMATCH
        DateRule pubAsCommencement = DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(v1)
                .sourceDocument(sourceDoc)
                .ruleType(DateRuleType.COMMENCEMENT)
                .dateRole(DateRole.PUBLICATION_DATE)
                .effectiveDate(LocalDate.of(2020, 7, 20))
                .description("Publication date used as commencement")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("legal-reviewer")
                .reviewedAt(Instant.now())
                .build();
        assertThat(engine.evaluate(factsFor(DateRole.QUERY_REFERENCE_DATE, queryDate),
                DateRole.QUERY_REFERENCE_DATE, List.of(v1), List.of(pubAsCommencement), List.of())
                .decisions().get(0).exclusionReason()).isEqualTo(VersionExclusionReason.DATE_ROLE_MISMATCH);
    }

    @Test
    void userProvidedSelectedDateEmitsAssertionWarningWithoutDuplicatesAndPreservesExistingWarnings() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        DatedFact userFact = DatedFact.userProvided(DateRole.TRANSACTION_DATE, LocalDate.of(2021, 5, 10), "2021-05-10");
        DatedFact modelFact = DatedFact.modelSuggested(DateRole.FILING_DATE, LocalDate.of(2021, 6, 1), "2021-06-01", "LLM guess");
        assertThat(userFact.isIndependentlyVerified()).isFalse();
        assertThat(modelFact.isIndependentlyVerified()).isFalse();

        StructuredQueryFacts facts = new StructuredQueryFacts(
                Map.of(
                        DateRole.TRANSACTION_DATE, userFact,
                        DateRole.FILING_DATE, modelFact
                ),
                null,
                null,
                List.of()
        );

        TemporalEvaluationResult result = engine.evaluate(
                facts, DateRole.TRANSACTION_DATE, List.of(v1), List.of(), List.of());

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(result.warnings()).containsExactlyInAnyOrder(
                "Unverified model-suggested date facts were excluded from applicability evaluation.",
                TemporalRuleEngine.USER_PROVIDED_DATE_WARNING
        );
        assertThat(result.warnings().stream().filter(w -> w.equals(TemporalRuleEngine.USER_PROVIDED_DATE_WARNING)).count())
                .isEqualTo(1L);
    }

    @Test
    void unrelatedUserProvidedDateDoesNotEmitAssertionWarningWhenSystemDerivedSelected() {
        ProvisionVersion v1 = version(LocalDate.of(2020, 7, 20), null, true);
        DatedFact systemFiling = DatedFact.systemDerived(DateRole.FILING_DATE, LocalDate.of(2021, 6, 1), "System court docket timestamp");
        DatedFact unrelatedUserTx = DatedFact.userProvided(DateRole.TRANSACTION_DATE, LocalDate.of(2021, 5, 10), "2021-05-10");

        StructuredQueryFacts facts = new StructuredQueryFacts(
                Map.of(
                        DateRole.FILING_DATE, systemFiling,
                        DateRole.TRANSACTION_DATE, unrelatedUserTx
                ),
                null,
                null,
                List.of()
        );

        TemporalEvaluationResult result = engine.evaluate(
                facts, DateRole.FILING_DATE, List.of(v1), List.of(), List.of());

        assertThat(result.status()).isEqualTo(TemporalOutcomeStatus.APPLICABLE_DETERMINED);
        assertThat(result.evaluatedDateRole()).isEqualTo(DateRole.FILING_DATE);
        assertThat(facts.getCandidateFact(DateRole.FILING_DATE).orElseThrow().source()).isEqualTo(FactSource.SYSTEM_DERIVED);
        assertThat(result.warnings()).doesNotContain(TemporalRuleEngine.USER_PROVIDED_DATE_WARNING);
    }

    private ProvisionVersion version(LocalDate validFrom, LocalDate validTo, boolean openEnded) {
        return version(validFrom, validTo, openEnded, VerificationStatus.VERIFIED);
    }

    private ProvisionVersion version(LocalDate validFrom, LocalDate validTo, boolean openEnded, VerificationStatus verStatus) {
        return ProvisionVersion.builder()
                .id(UUID.randomUUID())
                .provision(provision)
                .instrument(instrument)
                .sourceDocument(sourceDoc)
                .versionNumber(1)
                .contentText("Provision text")
                .validFrom(validFrom)
                .validTo(validTo)
                .isOpenEnded(openEnded)
                .legalStatus(LegalStatus.IN_FORCE)
                .verificationStatus(verStatus)
                .build();
    }

    private DateRule approvedRule(ProvisionVersion version, DateRuleType type, LocalDate effectiveDate) {
        return DateRule.builder()
                .id(UUID.randomUUID())
                .provisionVersion(version)
                .sourceDocument(sourceDoc)
                .ruleType(type)
                .dateRole(DateRole.fromRuleType(type).orElse(null))
                .effectiveDate(effectiveDate)
                .description("Approved rule")
                .verificationStatus(VerificationStatus.VERIFIED)
                .reviewStatus(TemporalRuleReviewStatus.APPROVED)
                .reviewedBy("legal-reviewer")
                .reviewedAt(Instant.now())
                .build();
    }

    private StructuredQueryFacts factsFor(DateRole role, LocalDate date) {
        return new StructuredQueryFacts(
                Map.of(role, DatedFact.userProvided(role, date, date.toString())),
                null,
                null,
                List.of()
        );
    }
}
