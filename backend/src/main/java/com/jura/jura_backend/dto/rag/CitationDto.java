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
public class CitationDto {

    @JsonProperty("evidence_id")
    private String evidenceId;

    @JsonProperty("instrument_name")
    private String instrumentName;

    @JsonProperty("instrument_type")
    private String instrumentType;

    @JsonProperty("section_number")
    private String sectionNumber;

    @JsonProperty("provision_title")
    private String provisionTitle;

    @JsonProperty("provision_version_id")
    private String provisionVersionId;

    @JsonProperty("provision_version_number")
    private Integer provisionVersionNumber;

    @JsonProperty("document_id")
    private String documentId;

    @JsonProperty("source_document_title")
    private String sourceDocumentTitle;

    @JsonProperty("page_start")
    private Integer pageStart;

    @JsonProperty("page_end")
    private Integer pageEnd;

    @JsonProperty("official_source_url")
    private String officialSourceUrl;

    @JsonProperty("corpus_release_id")
    private String corpusReleaseId;
}
