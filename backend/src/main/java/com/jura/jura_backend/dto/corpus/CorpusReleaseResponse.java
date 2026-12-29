package com.jura.jura_backend.dto.corpus;

import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class CorpusReleaseResponse {

    private UUID id;
    private String releaseTag;
    private String title;
    private String description;
    private CorpusReleaseStatus status;
    private Instant publishedAt;
    private String createdBy;
    private Instant createdAt;
    private List<UUID> provisionVersionIds;
}
