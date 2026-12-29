package com.jura.jura_backend.dto.corpus;

import com.jura.jura_backend.entity.enums.LegalUnitType;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.UUID;

@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class HydratedChunkDto {

    private String chunkId;
    private UUID qdrantPointId;
    private UUID instrumentId;
    private UUID provisionId;
    private UUID provisionVersionId;
    private UUID sourceDocumentId;
    private UUID corpusReleaseId;
    private LegalUnitType unitType;
    private String chapter;
    private String sectionOrRule;
    private String heading;
    private Integer pageStart;
    private Integer pageEnd;
    private Integer chunkIndex;
    private Integer totalChunksInUnit;
    private String chunkText;
}
