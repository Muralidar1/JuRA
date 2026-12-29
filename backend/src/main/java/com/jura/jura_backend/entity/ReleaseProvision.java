package com.jura.jura_backend.entity;

import com.jura.jura_backend.entity.enums.CorpusReleaseStatus;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreRemove;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(
    name = "release_provisions",
    uniqueConstraints = @UniqueConstraint(
        name = "uq_release_provisions_release_ver",
        columnNames = {"corpus_release_id", "provision_version_id"}
    )
)
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ReleaseProvision {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "corpus_release_id", nullable = false)
    private CorpusRelease corpusRelease;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "provision_version_id", nullable = false)
    private ProvisionVersion provisionVersion;

    @Column(name = "included_at", nullable = false, updatable = false)
    private Instant includedAt;

    @PrePersist
    void onCreate() {
        if (corpusRelease != null && corpusRelease.getPersistedStatus() != null
                && corpusRelease.getPersistedStatus() != CorpusReleaseStatus.DRAFT) {
            throw new IllegalStateException(
                "Cannot add provision version to immutable corpus release '" + corpusRelease.getReleaseTag() + "'"
            );
        }
        if (id == null) {
            id = UUID.randomUUID();
        }
        if (includedAt == null) {
            includedAt = Instant.now();
        }
    }

    @PreRemove
    void onRemove() {
        if (corpusRelease != null && corpusRelease.getPersistedStatus() != null
                && corpusRelease.getPersistedStatus() != CorpusReleaseStatus.DRAFT) {
            throw new IllegalStateException(
                "Cannot remove provision version from immutable corpus release '" + corpusRelease.getReleaseTag() + "'"
            );
        }
    }
}
