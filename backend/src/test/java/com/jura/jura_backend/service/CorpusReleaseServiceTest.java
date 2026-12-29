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
import com.jura.jura_backend.repository.CorpusReleaseRepository;
import com.jura.jura_backend.repository.ProvisionVersionRepository;
import com.jura.jura_backend.repository.ReleaseProvisionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

@Timeout(value = 60, unit = TimeUnit.SECONDS)
@ExtendWith(MockitoExtension.class)
class CorpusReleaseServiceTest {

    @Mock
    private CorpusReleaseRepository corpusReleaseRepository;

    @Mock
    private ProvisionVersionRepository provisionVersionRepository;

    @Mock
    private ReleaseProvisionRepository releaseProvisionRepository;

    @InjectMocks
    private CorpusReleaseService corpusReleaseService;

    private UUID releaseId;
    private UUID versionId;
    private CorpusRelease draftRelease;
    private ProvisionVersion provisionVersion;

    @BeforeEach
    void setUp() {
        releaseId = UUID.randomUUID();
        versionId = UUID.randomUUID();

        draftRelease = CorpusRelease.builder()
                .id(releaseId)
                .releaseTag("cpa-v1.0.0")
                .title("CPA Initial Release")
                .status(CorpusReleaseStatus.DRAFT)
                .createdBy("reviewer@jura.law")
                .createdAt(Instant.now())
                .build();

        provisionVersion = ProvisionVersion.builder()
                .id(versionId)
                .versionNumber(1)
                .contentText("Sample provision text")
                .build();
    }

    @Test
    void shouldCreateDraftReleaseWithProvisionVersions() {
        CreateCorpusReleaseRequest request = CreateCorpusReleaseRequest.builder()
                .releaseTag("cpa-v1.0.0")
                .title("CPA Initial Release")
                .provisionVersionIds(List.of(versionId))
                .build();

        ReleaseProvision link = ReleaseProvision.builder()
                .id(UUID.randomUUID())
                .corpusRelease(draftRelease)
                .provisionVersion(provisionVersion)
                .includedAt(Instant.now())
                .build();

        when(corpusReleaseRepository.findByReleaseTag("cpa-v1.0.0")).thenReturn(Optional.empty());
        when(corpusReleaseRepository.save(any(CorpusRelease.class))).thenReturn(draftRelease);
        when(provisionVersionRepository.findById(versionId)).thenReturn(Optional.of(provisionVersion));
        when(releaseProvisionRepository.existsByCorpusReleaseIdAndProvisionVersionId(releaseId, versionId))
                .thenReturn(false);
        when(releaseProvisionRepository.findByCorpusReleaseId(releaseId)).thenReturn(List.of(link));

        CorpusReleaseResponse response = corpusReleaseService.createDraftRelease(request, "reviewer@jura.law");

        assertNotNull(response);
        assertEquals("cpa-v1.0.0", response.getReleaseTag());
        assertEquals(CorpusReleaseStatus.DRAFT, response.getStatus());
        assertEquals(List.of(versionId), response.getProvisionVersionIds());
    }

    @Test
    void shouldRejectDuplicateReleaseTag() {
        CreateCorpusReleaseRequest request = CreateCorpusReleaseRequest.builder()
                .releaseTag("cpa-v1.0.0")
                .title("Duplicate")
                .build();

        when(corpusReleaseRepository.findByReleaseTag("cpa-v1.0.0")).thenReturn(Optional.of(draftRelease));

        assertThrows(DuplicateResourceException.class,
                () -> corpusReleaseService.createDraftRelease(request, "reviewer@jura.law"));
    }

    @Test
    void shouldPublishDraftRelease() {
        ReleaseProvision link = ReleaseProvision.builder()
                .id(UUID.randomUUID())
                .corpusRelease(draftRelease)
                .provisionVersion(provisionVersion)
                .includedAt(Instant.now())
                .build();

        when(corpusReleaseRepository.findById(releaseId)).thenReturn(Optional.of(draftRelease));
        when(releaseProvisionRepository.findByCorpusReleaseId(releaseId)).thenReturn(List.of(link));
        when(corpusReleaseRepository.save(any(CorpusRelease.class))).thenAnswer(inv -> inv.getArgument(0));

        CorpusReleaseResponse response = corpusReleaseService.publishRelease(releaseId);

        assertEquals(CorpusReleaseStatus.PUBLISHED, response.getStatus());
        assertNotNull(response.getPublishedAt());
    }

    @Test
    void shouldRejectPublishingEmptyRelease() {
        when(corpusReleaseRepository.findById(releaseId)).thenReturn(Optional.of(draftRelease));
        when(releaseProvisionRepository.findByCorpusReleaseId(releaseId)).thenReturn(List.of());

        assertThrows(InvalidRequestException.class, () -> corpusReleaseService.publishRelease(releaseId));
    }

    @Test
    void shouldRejectModifyingPublishedRelease() {
        draftRelease.setStatus(CorpusReleaseStatus.PUBLISHED);
        when(corpusReleaseRepository.findById(releaseId)).thenReturn(Optional.of(draftRelease));

        assertThrows(ForbiddenOperationException.class,
                () -> corpusReleaseService.addProvisionVersions(releaseId, List.of(versionId)));
    }
}
