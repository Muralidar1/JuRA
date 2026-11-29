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
public class ChunkRegistrationResponse {

    private UUID corpusReleaseId;
    private List<String> registeredChunkIds;
    private List<String> alreadyExistingChunkIds;
    private List<ChunkRegistrationRejectedItemDto> rejectedChunks;
    private boolean allSucceeded;
}
