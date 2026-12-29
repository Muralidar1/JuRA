package com.jura.jura_backend.dto.corpus;

import com.jura.jura_backend.entity.enums.DocumentType;
import com.jura.jura_backend.entity.enums.VerificationStatus;
import com.jura.jura_backend.entity.enums.VersionStatus;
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
public class SourceRegisterEntryDto {

    private UUID id;
    private String sourceCode;
    private UUID instrumentId;
    private String documentTitle;
    private DocumentType documentType;
    private String issuingAuthority;
    private String officialSourceUrl;
    private LocalDate publicationDate;
    private LocalDate commencementDate;
    private VersionStatus versionStatus;
    private VerificationStatus verificationStatus;
    private String reviewerNotes;
}
