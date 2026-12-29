package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@JsonIgnoreProperties(ignoreUnknown = true)
public class RagUncertaintyDto {

    @JsonProperty("insufficient_evidence")
    private boolean insufficientEvidence;

    @JsonProperty("missing_information")
    @Builder.Default
    private List<String> missingInformation = new ArrayList<>();

    @JsonProperty("rejected_evidence_ids")
    @Builder.Default
    private List<String> rejectedEvidenceIds = new ArrayList<>();

    @JsonProperty("conflicts")
    @Builder.Default
    private List<Map<String, Object>> conflicts = new ArrayList<>();

    @JsonProperty("notes")
    @Builder.Default
    private List<String> notes = new ArrayList<>();
}
