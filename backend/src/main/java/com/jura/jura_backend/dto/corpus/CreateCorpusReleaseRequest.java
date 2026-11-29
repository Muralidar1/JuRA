package com.jura.jura_backend.dto.corpus;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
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
public class CreateCorpusReleaseRequest {

    @NotBlank(message = "Release tag is required")
    @Size(max = 100, message = "Release tag must not exceed 100 characters")
    @Pattern(regexp = "^[a-zA-Z0-9._-]+$", message = "Release tag may only contain alphanumeric characters, dots, underscores, and hyphens")
    private String releaseTag;

    @NotBlank(message = "Title is required")
    @Size(max = 255, message = "Title must not exceed 255 characters")
    private String title;

    private String description;

    private List<UUID> provisionVersionIds;
}
