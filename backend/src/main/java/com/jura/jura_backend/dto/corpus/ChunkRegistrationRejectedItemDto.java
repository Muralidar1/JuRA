package com.jura.jura_backend.dto.corpus;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ChunkRegistrationRejectedItemDto {

    private String chunkId;
    private String reason;
    private boolean conflict;
}
