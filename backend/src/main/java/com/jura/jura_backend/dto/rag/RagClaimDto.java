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
public class RagClaimDto {

    @JsonProperty("claim_id")
    private String claimId;

    @JsonProperty("statement")
    private String statement;

    @JsonProperty("evidence_ids")
    @Builder.Default
    private List<String> evidenceIds = new ArrayList<>();

    @JsonProperty("unverified_evidence_ids")
    @Builder.Default
    private List<String> unverifiedEvidenceIds = new ArrayList<>();

    @JsonProperty("confidence")
    private Double confidence;

    @JsonProperty("validation_status")
    private String validationStatus;

    @JsonProperty("validation_reasons")
    @Builder.Default
    private List<String> validationReasons = new ArrayList<>();

    @JsonProperty("support_classification")
    private String supportClassification;

    @JsonProperty("citation_references")
    @Builder.Default
    private List<CitationDto> citationReferences = new ArrayList<>();

    @JsonProperty("quotation_references")
    @Builder.Default
    private List<QuotationReferenceDto> quotationReferences = new ArrayList<>();

    @JsonProperty("missing_required_provisions")
    @Builder.Default
    private List<String> missingRequiredProvisions = new ArrayList<>();
}
