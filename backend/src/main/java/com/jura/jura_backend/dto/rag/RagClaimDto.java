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

    @JsonProperty("statement")
    private String statement;

    @JsonProperty("evidence_ids")
    @Builder.Default
    private List<String> evidenceIds = new ArrayList<>();

    @JsonProperty("unverified_evidence_ids")
    @Builder.Default
    private List<String> unverifiedEvidenceIds = new ArrayList<>();
}
