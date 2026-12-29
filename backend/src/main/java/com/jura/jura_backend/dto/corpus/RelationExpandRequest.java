package com.jura.jura_backend.dto.corpus;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class RelationExpandRequest {

    @NotNull(message = "corpus_release_id is mandatory")
    @JsonProperty("corpus_release_id")
    private UUID corpusReleaseId;

    @NotNull(message = "eligible_provision_version_ids is mandatory")
    @JsonProperty("eligible_provision_version_ids")
    private List<UUID> eligibleProvisionVersionIds;

    @NotNull(message = "source_provision_ids is mandatory")
    @JsonProperty("source_provision_ids")
    private List<UUID> sourceProvisionIds;

    @Min(0)
    @Max(20)
    @Builder.Default
    @JsonProperty("max_expansions")
    private Integer maxExpansions = 5;
}
