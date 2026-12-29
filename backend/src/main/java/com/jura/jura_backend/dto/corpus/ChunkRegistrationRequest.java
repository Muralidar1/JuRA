package com.jura.jura_backend.dto.corpus;

import jakarta.validation.Valid;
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
public class ChunkRegistrationRequest {

    @NotNull(message = "corpusReleaseId is required")
    private UUID corpusReleaseId;

    @NotEmpty(message = "chunks must not be empty")
    @Size(max = 100, message = "At most 100 chunks may be registered per batch")
    private List<@Valid ChunkRegistrationItemDto> chunks;
}
