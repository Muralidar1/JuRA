package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.ArrayList;
import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@JsonIgnoreProperties(ignoreUnknown = true)
public class ValidationSummaryDto {

    @JsonProperty("total_claims")
    private int totalClaims;

    @JsonProperty("validated_claims")
    private int validatedClaims;

    @JsonProperty("partially_supported_claims")
    private int partiallySupportedClaims;

    @JsonProperty("unsupported_claims")
    private int unsupportedClaims;

    @JsonProperty("invalid_reference_claims")
    private int invalidReferenceClaims;

    @JsonProperty("invalid_quotation_claims")
    private int invalidQuotationClaims;

    @JsonProperty("contradicted_claims")
    private int contradictedClaims;

    @JsonProperty("requires_review_claims")
    private int requiresReviewClaims;

    @JsonProperty("total_quotations")
    private int totalQuotations;

    @JsonProperty("valid_quotations")
    private int validQuotations;

    @JsonProperty("invalid_quotations")
    private int invalidQuotations;

    @JsonProperty("rejected_evidence_ids")
    @Builder.Default
    private List<String> rejectedEvidenceIds = new ArrayList<>();

    @JsonProperty("missing_required_provisions")
    @Builder.Default
    private List<String> missingRequiredProvisions = new ArrayList<>();

    @JsonProperty("answer_withheld_policy_enabled")
    private boolean answerWithheldPolicyEnabled;

    @JsonProperty("support_assessment_method")
    private String supportAssessmentMethod;

    @JsonProperty("notes")
    @Builder.Default
    private List<String> notes = new ArrayList<>();
}
