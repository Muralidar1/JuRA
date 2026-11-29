package com.jura.jura_backend.dto.corpus;

import com.jura.jura_backend.entity.enums.LegalStatus;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDate;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class ProvisionVersionResponse {

    private UUID id;
    private UUID provisionId;
    private String provisionCode;
    private String provisionLabel;
    private UUID instrumentId;
    private String instrumentCode;
    private UUID sourceDocumentId;
    private String sourceCode;
    private Integer versionNumber;
    private String contentText;
    private LocalDate validFrom;
    private LocalDate validTo;
    private LegalStatus legalStatus;
    private String sourceLocation;
    private VerificationStatus verificationStatus;
    private String amendmentNote;
}
