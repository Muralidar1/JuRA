package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;
import java.util.Map;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@JsonInclude(JsonInclude.Include.NON_NULL)
public class RagQueryRequest {

    @JsonProperty("query_id")
    private UUID queryId;

    @JsonProperty("query")
    private String query;

    @JsonProperty("corpus_release_id")
    private UUID corpusReleaseId;

    @JsonProperty("eligible_provision_version_ids")
    private List<UUID> eligibleProvisionVersionIds;

    @JsonProperty("top_k")
    @Builder.Default
    private Integer topK = 5;

    @JsonProperty("min_score")
    private Double minScore;

    @JsonProperty("filters")
    private Map<String, Object> filters;
}
