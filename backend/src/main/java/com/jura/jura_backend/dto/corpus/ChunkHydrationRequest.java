package com.jura.jura_backend.dto.corpus;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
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
public class ChunkHydrationRequest {

    @NotNull(message = "corpusReleaseId is required")
    private UUID corpusReleaseId;

    @NotEmpty(message = "chunkIds must not be empty")
    @Size(max = 100, message = "At most 100 chunkIds may be hydrated per request")
    private List<@NotBlank(message = "chunkId must not be blank") String> chunkIds;
}
