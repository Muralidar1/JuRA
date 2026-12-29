package com.jura.jura_backend.dto.corpus;

import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class ChunkSearchResponse {

    @JsonProperty("corpus_release_id")
    private UUID corpusReleaseId;

    @JsonProperty("search_config")
    private String searchConfig;

    @JsonProperty("total_hits")
    private int totalHits;

    @Builder.Default
    @JsonProperty("results")
    private List<ChunkSearchHit> results = new ArrayList<>();

    @Builder.Default
    @JsonProperty("exact_identifier_matches")
    private List<ChunkSearchHit> exactIdentifierMatches = new ArrayList<>();

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    public static class ChunkSearchHit {

        @JsonProperty("chunk_id")
        private String chunkId;

        @JsonProperty("instrument_id")
        private UUID instrumentId;

        @JsonProperty("provision_id")
        private UUID provisionId;

        @JsonProperty("provision_version_id")
        private UUID provisionVersionId;

        @JsonProperty("document_id")
        private UUID documentId;

        @JsonProperty("section_number")
        private String sectionNumber;

        @JsonProperty("unit_type")
        private String unitType;

        @JsonProperty("heading")
        private String heading;

        @JsonProperty("page_start")
        private Integer pageStart;

        @JsonProperty("page_end")
        private Integer pageEnd;

        @JsonProperty("rank")
        private Integer rank;

        @JsonProperty("score")
        private Double score;

        @JsonProperty("exact_identifier_match")
        private Boolean exactIdentifierMatch;

        @JsonProperty("matched_identifier")
        private String matchedIdentifier;
    }
}
