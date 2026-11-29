package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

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
}
