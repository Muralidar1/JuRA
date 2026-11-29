package com.jura.jura_backend.dto.corpus;

import com.jura.jura_backend.entity.enums.LegalUnitType;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;
import java.util.UUID;

@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ChunkRegistrationItemDto {

    @NotBlank(message = "chunkId is required")
    @Size(max = 64, message = "chunkId must not exceed 64 characters")
    private String chunkId;

    @NotNull(message = "qdrantPointId is required")
    private UUID qdrantPointId;

    @NotNull(message = "instrumentId is required")
    private UUID instrumentId;

    @NotNull(message = "provisionId is required")
    private UUID provisionId;

    @NotNull(message = "provisionVersionId is required")
    private UUID provisionVersionId;

    @NotNull(message = "sourceDocumentId is required")
    private UUID sourceDocumentId;

    @NotNull(message = "unitType is required")
    private LegalUnitType unitType;

    @Size(max = 255)
    private String chapter;

    @Size(max = 150)
    private String sectionOrRule;

    @Size(max = 500)
    private String heading;

    @Builder.Default
    private List<String> subsections = List.of();

    @NotNull(message = "pageStart is required")
    @Min(value = 1, message = "pageStart must be >= 1")
    private Integer pageStart;

    @NotNull(message = "pageEnd is required")
    @Min(value = 1, message = "pageEnd must be >= 1")
    private Integer pageEnd;

    @NotNull(message = "chunkIndex is required")
    @Min(value = 0, message = "chunkIndex must be >= 0")
    private Integer chunkIndex;

    @NotNull(message = "totalChunksInUnit is required")
    @Min(value = 1, message = "totalChunksInUnit must be >= 1")
    private Integer totalChunksInUnit;

    @NotBlank(message = "chunkText is required")
    private String chunkText;

    @Builder.Default
    private Boolean parsedConfidently = Boolean.TRUE;
}
