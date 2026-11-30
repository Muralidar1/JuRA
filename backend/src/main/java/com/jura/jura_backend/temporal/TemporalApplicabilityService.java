package com.jura.jura_backend.temporal;

import com.jura.jura_backend.dto.query.SubmitQueryRequest;
import com.jura.jura_backend.entity.DateRule;
import com.jura.jura_backend.entity.ProvisionRelation;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.ReleaseProvision;
import com.jura.jura_backend.repository.DateRuleRepository;
import com.jura.jura_backend.repository.ProvisionRelationRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.UUID;

/**
 * Phase 7.6 & 7.7 coordinator service:
 * loads release-scoped ProvisionVersions, DateRules, and ProvisionRelations,
 * extracts structured query facts, runs TemporalRuleEngine, and builds a
 * TemporalAuditTrace.
 */
@Service
@RequiredArgsConstructor
public class TemporalApplicabilityService {

    private final ReleaseProvisionRepository releaseProvisionRepository;
    private final DateRuleRepository dateRuleRepository;
    private final ProvisionRelationRepository provisionRelationRepository;
    private final QueryFactExtractor queryFactExtractor;
    private final TemporalRuleEngine temporalRuleEngine;

    public record TemporalAssessment(
            boolean temporalFilteringApplied,
            List<UUID> eligibleProvisionVersionIds,
            TemporalEvaluationResult evaluationResult,
            TemporalAuditTrace auditTrace
    ) {}

    @Transactional(readOnly = true)
    public TemporalAssessment evaluateForRelease(UUID corpusReleaseId, SubmitQueryRequest request) {
        List<ProvisionVersion> candidateVersions = releaseProvisionRepository.findByCorpusReleaseId(corpusReleaseId)
                .stream()
                .map(ReleaseProvision::getProvisionVersion)
                .distinct()
                .toList();

        List<DateRule> rules = dateRuleRepository.findAll();
        List<ProvisionRelation> relations = provisionRelationRepository.findAll();

        StructuredQueryFacts facts = queryFactExtractor.extract(
                request.getQuery(),
                request.getDateFacts(),
                request.getProceedingType(),
                request.getJurisdiction(),
                List.of()
        );

        TemporalEvaluationResult evalResult = temporalRuleEngine.evaluate(
                facts,
                request.getPreferredDateRole(),
                candidateVersions,
                rules,
                relations
        );

        boolean applyFiltering = true;
        List<UUID> eligibleIds = evalResult.eligibleProvisionVersionIds();

        TemporalAuditTrace trace = TemporalAuditTrace.from(facts, evalResult, applyFiltering);
        return new TemporalAssessment(applyFiltering, eligibleIds, evalResult, trace);
    }
}
