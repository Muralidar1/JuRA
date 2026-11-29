package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.CorpusReleaseResponse;
import com.jura.jura_backend.dto.corpus.CreateCorpusReleaseRequest;
import com.jura.jura_backend.entity.CorpusRelease;
import com.jura.jura_backend.entity.ProvisionVersion;
import com.jura.jura_backend.entity.ReleaseProvision;
import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import com.jura.jura_backend.exception.DuplicateResourceException;
import com.jura.jura_backend.exception.ForbiddenOperationException;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.exception.ResourceNotFoundException;
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.ProvisionVersionRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * Manages immutable corpus releases and their included provision versions.
 */
@Service
@RequiredArgsConstructor
public class CorpusReleaseService {

    private final CorpusReleaseRepository corpusReleaseRepository;
    private final ProvisionVersionRepository provisionVersionRepository;
    private final ReleaseProvisionRepository releaseProvisionRepository;

    @Transactional
    public CorpusReleaseResponse createDraftRelease(CreateCorpusReleaseRequest request, String createdBy) {
        if (corpusReleaseRepository.findByReleaseTag(request.getReleaseTag()).isPresent()) {
            throw new DuplicateResourceException("Corpus release tag already exists: " + request.getReleaseTag());
        }

        CorpusRelease release = CorpusRelease.builder()
                .id(UUID.randomUUID())
                .releaseTag(request.getReleaseTag())
                .title(request.getTitle())
                .description(request.getDescription())
                .status(CorpusReleaseStatus.DRAFT)
                .createdBy(createdBy)
                .createdAt(Instant.now())
                .build();

        CorpusRelease saved = corpusReleaseRepository.save(release);

        if (request.getProvisionVersionIds() != null && !request.getProvisionVersionIds().isEmpty()) {
            attachProvisionVersions(saved, request.getProvisionVersionIds());
        }

        return toResponse(saved);
    }

    @Transactional
    public CorpusReleaseResponse addProvisionVersions(UUID releaseId, List<UUID> provisionVersionIds) {
        CorpusRelease release = findReleaseOrThrow(releaseId);
        ensureMutableDraft(release);

        if (provisionVersionIds == null || provisionVersionIds.isEmpty()) {
            throw new InvalidRequestException("At least one provisionVersionId is required");
        }

        attachProvisionVersions(release, provisionVersionIds);
        return toResponse(release);
    }

    @Transactional
    public CorpusReleaseResponse publishRelease(UUID releaseId) {
        CorpusRelease release = findReleaseOrThrow(releaseId);
        ensureMutableDraft(release);

        List<ReleaseProvision> provisions = releaseProvisionRepository.findByCorpusReleaseId(releaseId);
        if (provisions.isEmpty()) {
            throw new InvalidRequestException("Cannot publish an empty corpus release");
        }

        release.setStatus(CorpusReleaseStatus.PUBLISHED);
        release.setPublishedAt(Instant.now());
        CorpusRelease published = corpusReleaseRepository.save(release);
        return toResponse(published);
    }

    @Transactional(readOnly = true)
    public CorpusReleaseResponse getReleaseById(UUID releaseId) {
        return toResponse(findReleaseOrThrow(releaseId));
    }

    @Transactional(readOnly = true)
    public CorpusReleaseResponse getReleaseByTag(String releaseTag) {
        CorpusRelease release = corpusReleaseRepository.findByReleaseTag(releaseTag)
                .orElseThrow(() -> new ResourceNotFoundException("Corpus release not found: " + releaseTag));
        return toResponse(release);
    }

    private CorpusRelease findReleaseOrThrow(UUID releaseId) {
        return corpusReleaseRepository.findById(releaseId)
                .orElseThrow(() -> new ResourceNotFoundException("Corpus release not found: " + releaseId));
    }

    private void ensureMutableDraft(CorpusRelease release) {
        if (release.getStatus() != CorpusReleaseStatus.DRAFT) {
            throw new ForbiddenOperationException(
                "Corpus release '" + release.getReleaseTag() + "' is immutable in status " + release.getStatus()
            );
        }
    }

    private void attachProvisionVersions(CorpusRelease release, List<UUID> provisionVersionIds) {
        for (UUID versionId : provisionVersionIds) {
            if (releaseProvisionRepository.existsByCorpusReleaseIdAndProvisionVersionId(release.getId(), versionId)) {
                continue;
            }
            ProvisionVersion version = provisionVersionRepository.findById(versionId)
                    .orElseThrow(() -> new ResourceNotFoundException("ProvisionVersion not found: " + versionId));

            ReleaseProvision link = ReleaseProvision.builder()
                    .id(UUID.randomUUID())
                    .corpusRelease(release)
                    .provisionVersion(version)
                    .includedAt(Instant.now())
                    .build();
            releaseProvisionRepository.save(link);
        }
    }

    private CorpusReleaseResponse toResponse(CorpusRelease release) {
        List<UUID> versionIds = releaseProvisionRepository.findByCorpusReleaseId(release.getId()).stream()
                .map(rp -> rp.getProvisionVersion().getId())
                .toList();

        return CorpusReleaseResponse.builder()
                .id(release.getId())
                .releaseTag(release.getReleaseTag())
                .title(release.getTitle())
                .description(release.getDescription())
                .status(release.getStatus())
                .publishedAt(release.getPublishedAt())
                .createdBy(release.getCreatedBy())
                .createdAt(release.getCreatedAt())
                .provisionVersionIds(versionIds)
                .build();
    }
}
