package com.jura.jura_backend.temporal;

import com.jura.jura_backend.client.PythonRagClient;
import com.jura.jura_backend.dto.query.LegalQueryResponse;
import com.jura.jura_backend.dto.query.SubmitQueryRequest;
import com.jura.jura_backend.dto.rag.RagQueryRequest;
import com.jura.jura_backend.dto.rag.RagResponseDto;
import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DateRuleType;
import com.jura.jura_backend.entity.enums.QueryStatus;
import com.jura.jura_backend.service.QueryOrchestrationService;
import com.jura.jura_backend.service.QueryPersistenceService;
import com.jura.jura_backend.service.QueryPersistenceService.PendingQueryContext;
import com.jura.jura_backend.temporal.TemporalApplicabilityService.TemporalAssessment;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * Phase 7.6 & 7.7: Verifies retrieval eligibility constraint passing and
 * structured temporal audit trace recording.
 */
@ExtendWith(MockitoExtension.class)
class TemporalAuditAndIntegrationTest {

    @Mock
    private QueryPersistenceService queryPersistenceService;

    @Mock
    private PythonRagClient pythonRagClient;

    @Mock
    private TemporalApplicabilityService temporalApplicabilityService;

    @InjectMocks
    private QueryOrchestrationService orchestrationService;

    @Test
    void auditTraceRecordsIncludedExcludedRulesMissingInfoAndFacts() {
        UUID vIncluded = UUID.randomUUID();
        UUID vExcluded = UUID.randomUUID();
        UUID provId = UUID.randomUUID();
        UUID ruleId = UUID.randomUUID();
        LocalDate txDate = LocalDate.of(2021, 5, 10);

        StructuredQueryFacts facts = new StructuredQueryFacts(
                Map.of(DateRole.TRANSACTION_DATE, DatedFact.userProvided(DateRole.TRANSACTION_DATE, txDate, txDate.toString())),
                null,
                null,
                List.of("proceedingType")
        );

        TemporalEvaluationResult eval = new TemporalEvaluationResult(
                TemporalOutcomeStatus.APPLICABLE_DETERMINED,
                DateRole.TRANSACTION_DATE,
                txDate,
                List.of(vIncluded),
                List.of(vExcluded),
                List.of(),
                List.of(
                        new VersionDecision(vIncluded, provId, true, false, null, "Applicable", List.of(ruleId)),
                        new VersionDecision(vExcluded, provId, false, false, VersionExclusionReason.SUPERSEDED_OR_AMENDED, "Superseded", List.of(ruleId))
                ),
                List.of(),
                List.of(),
                List.of("proceedingType"),
                List.of()
        );

        TemporalAuditTrace trace = TemporalAuditTrace.from(facts, eval, true);

        assertThat(trace.temporalFilteringApplied()).isTrue();
        assertThat(trace.evaluatedDateRole()).isEqualTo(DateRole.TRANSACTION_DATE);
        assertThat(trace.evaluatedDate()).isEqualTo(txDate);
        assertThat(trace.dateFactsConsidered()).hasSize(1);
        assertThat(trace.rulesApplied()).containsExactly(ruleId);
        assertThat(trace.versionsIncluded()).containsExactly(vIncluded);
        assertThat(trace.versionsExcluded()).hasSize(1);
        assertThat(trace.versionsExcluded().get(0).reason()).isEqualTo(VersionExclusionReason.SUPERSEDED_OR_AMENDED);
        assertThat(trace.missingInformation()).containsExactly("proceedingType");
    }

    @Test
    void orchestrationPassesTemporallyFilteredEligibleIdsToPython() {
        UUID queryId = UUID.randomUUID();
        UUID releaseId = UUID.randomUUID();
        UUID vEligible = UUID.randomUUID();
        UUID vExcluded = UUID.randomUUID();
        LocalDate txDate = LocalDate.of(2021, 5, 10);

        SubmitQueryRequest request = SubmitQueryRequest.builder()
                .query("What applies to my 2021 purchase?")
                .corpusReleaseId(releaseId)
                .dateFacts(Map.of(DateRole.TRANSACTION_DATE, txDate))
                .build();

        when(queryPersistenceService.createPendingQuery("user@jura.law", request))
                .thenReturn(new PendingQueryContext(queryId, "corr-1", request.getQuery(), releaseId, List.of(vEligible, vExcluded)));

        TemporalEvaluationResult eval = new TemporalEvaluationResult(
                TemporalOutcomeStatus.APPLICABLE_DETERMINED,
                DateRole.TRANSACTION_DATE,
                txDate,
                List.of(vEligible),
                List.of(vExcluded),
                List.of(),
                List.of(),
                List.of(),
                List.of(),
                List.of(),
                List.of()
        );
        TemporalAuditTrace trace = TemporalAuditTrace.from(null, eval, true);
        when(temporalApplicabilityService.evaluateForRelease(releaseId, request))
                .thenReturn(new TemporalAssessment(true, List.of(vEligible), eval, trace));

        RagResponseDto ragDto = RagResponseDto.builder().status("ANSWERED").build();
        when(pythonRagClient.query(any(RagQueryRequest.class), eq("corr-1"))).thenReturn(ragDto);
        when(queryPersistenceService.completeQuery(queryId, releaseId, List.of(vEligible), ragDto))
                .thenReturn(LegalQueryResponse.builder().queryId(queryId).status(QueryStatus.ANSWERED).temporalAuditTrace(trace).build());

        LegalQueryResponse response = orchestrationService.submitQuery("user@jura.law", request);

        ArgumentCaptor<RagQueryRequest> ragCaptor = ArgumentCaptor.forClass(RagQueryRequest.class);
        verify(pythonRagClient).query(ragCaptor.capture(), eq("corr-1"));
        assertThat(ragCaptor.getValue().getEligibleProvisionVersionIds()).containsExactly(vEligible);
        assertThat(ragCaptor.getValue().getCorpusReleaseId()).isEqualTo(releaseId);
        verify(queryPersistenceService).saveTemporalAuditTrace(queryId, trace);
        assertThat(response.getStatus()).isEqualTo(QueryStatus.ANSWERED);
    }

    @Test
    void orchestrationShortCircuitsToNeedsFactsWithoutCallingPythonWhenTemporalFactsMissing() {
        UUID queryId = UUID.randomUUID();
        UUID releaseId = UUID.randomUUID();
        UUID v1 = UUID.randomUUID();

        SubmitQueryRequest request = SubmitQueryRequest.builder()
                .query("Which version applied?")
                .corpusReleaseId(releaseId)
                .applyTemporalFiltering(true)
                .build();

        when(queryPersistenceService.createPendingQuery("user@jura.law", request))
                .thenReturn(new PendingQueryContext(queryId, "corr-2", request.getQuery(), releaseId, List.of(v1)));

        TemporalEvaluationResult eval = new TemporalEvaluationResult(
                TemporalOutcomeStatus.NEEDS_FACTS,
                null,
                null,
                List.of(),
                List.of(),
                List.of(v1),
                List.of(),
                List.of(),
                List.of(),
                List.of("Missing verified date"),
                List.of()
        );
        TemporalAuditTrace trace = TemporalAuditTrace.from(null, eval, true);
        when(temporalApplicabilityService.evaluateForRelease(releaseId, request))
                .thenReturn(new TemporalAssessment(true, List.of(), eval, trace));
        when(queryPersistenceService.completeWithTemporalOutcome(
                eq(queryId), eq(QueryStatus.NEEDS_FACTS), eq("TEMPORAL_NEEDS_FACTS"), any(), eq(trace)))
                .thenReturn(LegalQueryResponse.builder().queryId(queryId).status(QueryStatus.NEEDS_FACTS).temporalAuditTrace(trace).build());

        LegalQueryResponse response = orchestrationService.submitQuery("user@jura.law", request);

        verifyNoInteractions(pythonRagClient);
        assertThat(response.getStatus()).isEqualTo(QueryStatus.NEEDS_FACTS);
        assertThat(response.getTemporalAuditTrace().missingInformation()).containsExactly("Missing verified date");
    }

    @Test
    void orchestrationShortCircuitsToConflictWithoutCallingPythonWhenApprovedRulesConflict() {
        UUID queryId = UUID.randomUUID();
        UUID releaseId = UUID.randomUUID();
        UUID v1 = UUID.randomUUID();
        LocalDate txDate = LocalDate.of(2021, 5, 10);

        SubmitQueryRequest request = SubmitQueryRequest.builder()
                .query("Check applicability")
                .corpusReleaseId(releaseId)
                .dateFacts(Map.of(DateRole.TRANSACTION_DATE, txDate))
                .build();

        when(queryPersistenceService.createPendingQuery("user@jura.law", request))
                .thenReturn(new PendingQueryContext(queryId, "corr-3", request.getQuery(), releaseId, List.of(v1)));

        RuleConflict conflict = new RuleConflict(v1, DateRuleType.COMMENCEMENT, DateRole.COMMENCEMENT_EFFECTIVE_DATE,
                List.of(UUID.randomUUID(), UUID.randomUUID()), "Conflicting dates");
        TemporalEvaluationResult eval = new TemporalEvaluationResult(
                TemporalOutcomeStatus.CONFLICT,
                DateRole.TRANSACTION_DATE,
                txDate,
                List.of(),
                List.of(),
                List.of(v1),
                List.of(),
                List.of(conflict),
                List.of(),
                List.of(),
                List.of()
        );
        TemporalAuditTrace trace = TemporalAuditTrace.from(null, eval, true);
        when(temporalApplicabilityService.evaluateForRelease(releaseId, request))
                .thenReturn(new TemporalAssessment(true, List.of(), eval, trace));
        when(queryPersistenceService.completeWithTemporalOutcome(
                eq(queryId), eq(QueryStatus.CONFLICT), eq("TEMPORAL_CONFLICT"), any(), eq(trace)))
                .thenReturn(LegalQueryResponse.builder().queryId(queryId).status(QueryStatus.CONFLICT).temporalAuditTrace(trace).build());

        LegalQueryResponse response = orchestrationService.submitQuery("user@jura.law", request);

        verifyNoInteractions(pythonRagClient);
        assertThat(response.getStatus()).isEqualTo(QueryStatus.CONFLICT);
        assertThat(response.getTemporalAuditTrace().conflicts()).hasSize(1);
    }

    @Test
    void orchestrationShortCircuitsPartialUncertaintyWithoutCallingPython() {
        UUID queryId = UUID.randomUUID();
        UUID releaseId = UUID.randomUUID();
        UUID vEligible = UUID.randomUUID();
        UUID vUncertain = UUID.randomUUID();
        LocalDate txDate = LocalDate.of(2021, 5, 10);

        SubmitQueryRequest request = SubmitQueryRequest.builder()
                .query("Check partial uncertainty")
                .corpusReleaseId(releaseId)
                .dateFacts(Map.of(DateRole.TRANSACTION_DATE, txDate))
                .build();

        when(queryPersistenceService.createPendingQuery("user@jura.law", request))
                .thenReturn(new PendingQueryContext(queryId, "corr-4", request.getQuery(), releaseId, List.of(vEligible, vUncertain)));

        TemporalEvaluationResult eval = new TemporalEvaluationResult(
                TemporalOutcomeStatus.UNCERTAIN,
                DateRole.TRANSACTION_DATE,
                txDate,
                List.of(vEligible),
                List.of(),
                List.of(vUncertain),
                List.of(),
                List.of(),
                List.of(),
                List.of(),
                List.of()
        );
        TemporalAuditTrace trace = TemporalAuditTrace.from(null, eval, true);
        when(temporalApplicabilityService.evaluateForRelease(releaseId, request))
                .thenReturn(new TemporalAssessment(true, List.of(vEligible), eval, trace));
        when(queryPersistenceService.completeWithTemporalOutcome(
                eq(queryId), eq(QueryStatus.TEMPORAL_UNCERTAIN), eq("TEMPORAL_PARTIAL_UNCERTAINTY"), any(), eq(trace)))
                .thenReturn(LegalQueryResponse.builder()
                        .queryId(queryId)
                        .status(QueryStatus.TEMPORAL_UNCERTAIN)
                        .errorCode("TEMPORAL_PARTIAL_UNCERTAINTY")
                        .temporalAuditTrace(trace)
                        .build());

        LegalQueryResponse response = orchestrationService.submitQuery("user@jura.law", request);

        verifyNoInteractions(pythonRagClient);
        assertThat(response.getStatus()).isEqualTo(QueryStatus.TEMPORAL_UNCERTAIN);
        assertThat(response.getErrorCode()).isEqualTo("TEMPORAL_PARTIAL_UNCERTAINTY");
        assertThat(response.getTemporalAuditTrace().versionsIncluded()).containsExactly(vEligible);
    }

    @Test
    void orchestrationShortCircuitsNoApplicableVersionWithoutCallingPython() {
        UUID queryId = UUID.randomUUID();
        UUID releaseId = UUID.randomUUID();
        UUID vExcluded = UUID.randomUUID();
        LocalDate txDate = LocalDate.of(2018, 1, 1);

        SubmitQueryRequest request = SubmitQueryRequest.builder()
                .query("Check pre-commencement query")
                .corpusReleaseId(releaseId)
                .dateFacts(Map.of(DateRole.TRANSACTION_DATE, txDate))
                .build();

        when(queryPersistenceService.createPendingQuery("user@jura.law", request))
                .thenReturn(new PendingQueryContext(queryId, "corr-5", request.getQuery(), releaseId, List.of(vExcluded)));

        TemporalEvaluationResult eval = new TemporalEvaluationResult(
                TemporalOutcomeStatus.NO_APPLICABLE_VERSION,
                DateRole.TRANSACTION_DATE,
                txDate,
                List.of(),
                List.of(vExcluded),
                List.of(),
                List.of(new VersionDecision(vExcluded, UUID.randomUUID(), false, false,
                        VersionExclusionReason.BEFORE_COMMENCEMENT, "Before commencement", List.of())),
                List.of(),
                List.of(),
                List.of(),
                List.of()
        );
        TemporalAuditTrace trace = TemporalAuditTrace.from(null, eval, true);
        when(temporalApplicabilityService.evaluateForRelease(releaseId, request))
                .thenReturn(new TemporalAssessment(true, List.of(), eval, trace));
        when(queryPersistenceService.completeWithTemporalOutcome(
                eq(queryId), eq(QueryStatus.TEMPORAL_NON_APPLICABLE), eq("TEMPORAL_NO_APPLICABLE_VERSION"), any(), eq(trace)))
                .thenReturn(LegalQueryResponse.builder()
                        .queryId(queryId)
                        .status(QueryStatus.TEMPORAL_NON_APPLICABLE)
                        .errorCode("TEMPORAL_NO_APPLICABLE_VERSION")
                        .temporalAuditTrace(trace)
                        .build());

        LegalQueryResponse response = orchestrationService.submitQuery("user@jura.law", request);

        verifyNoInteractions(pythonRagClient);
        assertThat(response.getStatus()).isEqualTo(QueryStatus.TEMPORAL_NON_APPLICABLE);
        assertThat(response.getErrorCode()).isEqualTo("TEMPORAL_NO_APPLICABLE_VERSION");
        assertThat(response.getTemporalAuditTrace().versionsExcluded()).hasSize(1);
    }
}
