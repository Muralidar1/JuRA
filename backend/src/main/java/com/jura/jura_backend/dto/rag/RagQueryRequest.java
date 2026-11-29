package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.Map;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@JsonInclude(JsonInclude.Include.NON_NULL)
public class RagQueryRequest {

    @JsonProperty("query")
    private String query;

    @JsonProperty("corpus_release_id")
    private UUID corpusReleaseId;

    @JsonProperty("top_k")
    @Builder.Default
    private Integer topK = 5;

    @JsonProperty("min_score")
    private Double minScore;

    @JsonProperty("filters")
    private Map<String, Object> filters;
}
