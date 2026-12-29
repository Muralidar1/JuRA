package com.jura.jura_backend.entity;

import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;

@Entity
@Table(
    name = "provision_versions",
    uniqueConstraints = @UniqueConstraint(
        name = "uq_provision_versions_prov_ver",
        columnNames = {"provision_id", "version_number"}
    )
)
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ProvisionVersion {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "provision_id", nullable = false)
    private Provision provision;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "instrument_id", nullable = false)
    private Instrument instrument;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "source_document_id", nullable = false)
    private SourceDocument sourceDocument;

    @Column(name = "version_number", nullable = false)
    private Integer versionNumber;

    @Column(name = "content_text", nullable = false, columnDefinition = "TEXT")
    private String contentText;

    @Column(name = "valid_from")
    private LocalDate validFrom;

    @Column(name = "valid_to")
    private LocalDate validTo;

    @Builder.Default
    @Column(name = "is_open_ended", nullable = false)
    private boolean isOpenEnded = false;

    @Enumerated(EnumType.STRING)
    @Column(name = "legal_status", nullable = false, length = 50)
    private LegalStatus legalStatus;

    @Column(name = "source_location", length = 255)
    private String sourceLocation;

    @Enumerated(EnumType.STRING)
    @Column(name = "verification_status", nullable = false, length = 50)
    private VerificationStatus verificationStatus;

    @Column(name = "amendment_note", columnDefinition = "TEXT")
    private String amendmentNote;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    @PrePersist
    void onCreate() {
        validateIntervalAndVersion();
        Instant now = Instant.now();
        if (id == null) {
            id = UUID.randomUUID();
        }
        if (createdAt == null) {
            createdAt = now;
        }
        updatedAt = now;
    }

    @PreUpdate
    void onUpdate() {
        validateIntervalAndVersion();
        updatedAt = Instant.now();
    }

    private void validateIntervalAndVersion() {
        if (versionNumber == null || versionNumber < 1) {
            throw new IllegalArgumentException("versionNumber must be >= 1");
        }
        if (validFrom != null && validTo != null && !validFrom.isBefore(validTo)) {
            throw new IllegalArgumentException(
                "Invalid half-open interval [valid_from, valid_to): validFrom must be strictly before validTo"
            );
        }
    }
}
