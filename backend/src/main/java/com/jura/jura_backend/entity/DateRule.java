package com.jura.jura_backend.entity;

import com.jura.jura_backend.entity.enums.DateRole;
import com.jura.jura_backend.entity.enums.DateRuleType;
import com.jura.jura_backend.entity.enums.TemporalRuleReviewStatus;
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
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;

@Entity
@Table(name = "date_rules")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class DateRule {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "instrument_id")
    private Instrument instrument;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "provision_id")
    private Provision provision;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "provision_version_id")
    private ProvisionVersion provisionVersion;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "source_document_id", nullable = false)
    private SourceDocument sourceDocument;

    @Enumerated(EnumType.STRING)
    @Column(name = "rule_type", nullable = false, length = 50)
    private DateRuleType ruleType;

    @Enumerated(EnumType.STRING)
    @Column(name = "date_role", length = 50)
    private DateRole dateRole;

    @Column(name = "effective_date")
    private LocalDate effectiveDate;

    @Column(name = "effective_to")
    private LocalDate effectiveTo;

    @Column(name = "publication_date")
    private LocalDate publicationDate;

    @Column(name = "source_location", length = 255)
    private String sourceLocation;

    @Column(name = "description", nullable = false, columnDefinition = "TEXT")
    private String description;

    @Enumerated(EnumType.STRING)
    @Column(name = "verification_status", nullable = false, length = 50)
    private VerificationStatus verificationStatus;

    @Builder.Default
    @Enumerated(EnumType.STRING)
    @Column(name = "review_status", nullable = false, length = 50)
    private TemporalRuleReviewStatus reviewStatus = TemporalRuleReviewStatus.REVIEW_PENDING;

    @Column(name = "reviewed_by", length = 255)
    private String reviewedBy;

    @Column(name = "reviewed_at")
    private Instant reviewedAt;

    @Column(name = "confidence_note", columnDefinition = "TEXT")
    private String confidenceNote;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    @PrePersist
    void onCreate() {
        if (id == null) {
            id = UUID.randomUUID();
        }
        if (reviewStatus == null) {
            reviewStatus = TemporalRuleReviewStatus.REVIEW_PENDING;
        }
        if (createdAt == null) {
            createdAt = Instant.now();
        }
        validateApprovalIntegrity();
    }

    @PreUpdate
    void onUpdate() {
        validateApprovalIntegrity();
    }

    public void validateApprovalIntegrity() {
        if (reviewStatus == TemporalRuleReviewStatus.APPROVED) {
            if (reviewedBy == null || reviewedBy.isBlank() || reviewedAt == null) {
                throw new IllegalStateException(
                        "APPROVED DateRule requires non-blank reviewedBy and non-null reviewedAt");
            }
        }
    }
}
