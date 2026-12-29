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
public class RelationExpandResponse {

    @JsonProperty("corpus_release_id")
    private UUID corpusReleaseId;

    @Builder.Default
    @JsonProperty("inspected_relations")
    private List<InspectedRelationDto> inspectedRelations = new ArrayList<>();

    @Builder.Default
    @JsonProperty("linked_chunks")
    private List<LinkedChunkDto> linkedChunks = new ArrayList<>();

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    public static class InspectedRelationDto {

        @JsonProperty("relation_id")
        private UUID relationId;

        @JsonProperty("relation_type")
        private String relationType;

        @JsonProperty("source_provision_id")
        private UUID sourceProvisionId;

        @JsonProperty("target_provision_id")
        private UUID targetProvisionId;

        @JsonProperty("source_version_id")
        private UUID sourceVersionId;

        @JsonProperty("target_version_id")
        private UUID targetVersionId;

        @JsonProperty("verification_status")
        private String verificationStatus;

        @JsonProperty("included")
        private boolean included;

        @JsonProperty("exclusion_reason")
        private String exclusionReason;
    }

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    public static class LinkedChunkDto {

        @JsonProperty("chunk_id")
        private String chunkId;

        @JsonProperty("point_id")
        private String pointId;

        @JsonProperty("instrument_id")
        private UUID instrumentId;

        @JsonProperty("provision_id")
        private UUID provisionId;

        @JsonProperty("provision_version_id")
        private UUID provisionVersionId;

        @JsonProperty("document_id")
        private UUID documentId;

        @JsonProperty("corpus_release_id")
        private UUID corpusReleaseId;

        @JsonProperty("section_number")
        private String sectionNumber;

        @JsonProperty("heading")
        private String heading;

        @JsonProperty("page_start")
        private Integer pageStart;

        @JsonProperty("page_end")
        private Integer pageEnd;

        @JsonProperty("relation_id")
        private UUID relationId;

        @JsonProperty("relation_type")
        private String relationType;

        @JsonProperty("source_provision_id")
        private UUID sourceProvisionId;

        @JsonProperty("target_provision_id")
        private UUID targetProvisionId;

        @JsonProperty("expansion_depth")
        private int expansionDepth;

        @JsonProperty("reason")
        private String reason;
    }
}
