package com.jura.jura_backend.dto.corpus;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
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
public class ChunkSearchRequest {

    @NotNull(message = "corpus_release_id is mandatory")
    @JsonProperty("corpus_release_id")
    private UUID corpusReleaseId;

    @NotNull(message = "eligible_provision_version_ids is mandatory")
    @JsonProperty("eligible_provision_version_ids")
    private List<UUID> eligibleProvisionVersionIds;

    @NotBlank(message = "query must not be blank")
    @JsonProperty("query")
    private String query;

    @Min(1)
    @Max(50)
    @Builder.Default
    @JsonProperty("limit")
    private Integer limit = 10;
}
