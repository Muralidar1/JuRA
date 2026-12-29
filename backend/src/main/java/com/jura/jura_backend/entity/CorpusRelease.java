package com.jura.jura_backend.entity;

import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.PostLoad;
import jakarta.persistence.PostPersist;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreRemove;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import jakarta.persistence.Transient;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "corpus_releases")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class CorpusRelease {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @Column(name = "release_tag", nullable = false, unique = true, length = 100)
    private String releaseTag;

    @Column(name = "title", nullable = false, length = 255)
    private String title;

    @Column(name = "description", columnDefinition = "TEXT")
    private String description;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 50)
    @Builder.Default
    private CorpusReleaseStatus status = CorpusReleaseStatus.DRAFT;

    @Column(name = "published_at")
    private Instant publishedAt;

    @Column(name = "created_by", nullable = false, length = 255)
    private String createdBy;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    @Transient
    private CorpusReleaseStatus persistedStatus;

    @PostLoad
    @PostPersist
    void trackPersistedStatus() {
        this.persistedStatus = this.status;
    }

    @PrePersist
    void onCreate() {
        if (id == null) {
            id = UUID.randomUUID();
        }
        if (status == null) {
            status = CorpusReleaseStatus.DRAFT;
        }
        if (createdAt == null) {
            createdAt = Instant.now();
        }
        if (status == CorpusReleaseStatus.PUBLISHED && publishedAt == null) {
            publishedAt = Instant.now();
        }
    }

    @PreUpdate
    void onUpdate() {
        if (persistedStatus == CorpusReleaseStatus.PUBLISHED || persistedStatus == CorpusReleaseStatus.ARCHIVED) {
            throw new IllegalStateException(
                "Immutable corpus release '" + releaseTag + "' with status " + persistedStatus + " cannot be modified"
            );
        }
        if (status == CorpusReleaseStatus.PUBLISHED && publishedAt == null) {
            publishedAt = Instant.now();
        }
    }

    @PreRemove
    void onRemove() {
        if (persistedStatus == CorpusReleaseStatus.PUBLISHED || persistedStatus == CorpusReleaseStatus.ARCHIVED) {
            throw new IllegalStateException(
                "Immutable corpus release '" + releaseTag + "' with status " + persistedStatus + " cannot be deleted"
            );
        }
    }
}
