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
public class RagRetrievalMetadataDto {

    @JsonProperty("top_k")
    private Integer topK;

    @JsonProperty("min_score")
    private Double minScore;

    @JsonProperty("retrieved_count")
    private int retrievedCount;

    @JsonProperty("filtered_count")
    private int filteredCount;

    @JsonProperty("context_chunk_ids")
    @Builder.Default
    private List<String> contextChunkIds = new ArrayList<>();

    @JsonProperty("excluded_for_budget_ids")
    @Builder.Default
    private List<String> excludedForBudgetIds = new ArrayList<>();

    @JsonProperty("unhydrated_chunk_ids")
    @Builder.Default
    private List<String> unhydratedChunkIds = new ArrayList<>();

    @JsonProperty("estimated_context_tokens")
    private int estimatedContextTokens;

    @JsonProperty("context_overflow")
    private boolean contextOverflow;

    @JsonProperty("provider")
    private String provider;

    @JsonProperty("model_name")
    private String modelName;

    @JsonProperty("corpus_release_id")
    private String corpusReleaseId;

    @JsonProperty("retrieval_mode")
    private String retrievalMode;

    @JsonProperty("rrf_k")
    private Integer rrfK;

    @JsonProperty("max_relation_expansions")
    private Integer maxRelationExpansions;

    @JsonProperty("partial_failures")
    @Builder.Default
    private List<String> partialFailures = new ArrayList<>();

    @JsonProperty("retrieval_trace")
    private Map<String, Object> retrievalTrace;
}
