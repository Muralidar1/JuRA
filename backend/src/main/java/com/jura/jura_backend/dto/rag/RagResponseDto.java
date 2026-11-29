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
public class RagResponseDto {

    @JsonProperty("query")
    private String query;

    @JsonProperty("status")
    private String status;

    @JsonProperty("answer_summary")
    private String answerSummary;

    @JsonProperty("disclaimer")
    private String disclaimer;

    @JsonProperty("claims")
    @Builder.Default
    private List<RagClaimDto> claims = new ArrayList<>();

    @JsonProperty("uncertainty")
    private RagUncertaintyDto uncertainty;

    @JsonProperty("retrieval_metadata")
    private RagRetrievalMetadataDto retrievalMetadata;

    @JsonProperty("evidence")
    @Builder.Default
    private List<RagEvidenceDto> evidence = new ArrayList<>();
}
