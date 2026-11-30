package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@JsonIgnoreProperties(ignoreUnknown = true)
public class RagEvidenceDto {

    @JsonProperty("chunk_id")
    private String chunkId;

    @JsonProperty("point_id")
    private String pointId;

    @JsonProperty("score")
    private double score;

    @JsonProperty("instrument_id")
    private String instrumentId;

    @JsonProperty("provision_id")
    private String provisionId;

    @JsonProperty("provision_version_id")
    private String provisionVersionId;

    @JsonProperty("document_id")
    private String documentId;

    @JsonProperty("corpus_release_id")
    private String corpusReleaseId;

    @JsonProperty("section_number")
    private String sectionNumber;

    @JsonProperty("heading")
    private String heading;

    @JsonProperty("page_start")
    private Integer pageStart;

    @JsonProperty("page_end")
    private Integer pageEnd;

    @JsonProperty("legal_status")
    private String legalStatus;

    @JsonProperty("text")
    private String text;

    @JsonProperty("text_resolved")
    private boolean textResolved;

    @JsonProperty("semantic_rank")
    private Integer semanticRank;

    @JsonProperty("semantic_score")
    private Double semanticScore;

    @JsonProperty("full_text_rank")
    private Integer fullTextRank;

    @JsonProperty("full_text_score")
    private Double fullTextScore;

    @JsonProperty("rrf_score")
    private Double rrfScore;

    @JsonProperty("exact_identifier_match")
    private Boolean exactIdentifierMatch;

    @JsonProperty("matched_identifier")
    private String matchedIdentifier;

    @JsonProperty("initial_rank")
    private Integer initialRank;

    @JsonProperty("final_rank")
    private Integer finalRank;

    @JsonProperty("expansion_depth")
    private Integer expansionDepth;

    @JsonProperty("relation_type")
    private String relationType;

    @JsonProperty("relation_id")
    private String relationId;

    @JsonProperty("source_provision_id")
    private String sourceProvisionId;

    @JsonProperty("retrieval_origins")
    private List<String> retrievalOrigins;

    @JsonProperty("retrieval_reason")
    private String retrievalReason;
}
