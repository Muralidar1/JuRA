package com.jura.jura_backend.dto.corpus;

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
public class ChunkHydrationResponse {

    private UUID corpusReleaseId;
    private List<HydratedChunkDto> chunks;
    private List<String> missingChunkIds;
}
