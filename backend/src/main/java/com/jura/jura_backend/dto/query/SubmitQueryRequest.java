package com.jura.jura_backend.dto.query;

import com.jura.jura_backend.entity.enums.DateRole;
import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDate;
import java.util.Map;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class SubmitQueryRequest {

    @NotBlank(message = "Query must not be empty")
    @Size(max = 2000, message = "Query must not exceed 2000 characters")
    private String query;

    private UUID corpusReleaseId;

    @Min(value = 1, message = "topK must be at least 1")
    @Max(value = 50, message = "topK must not exceed 50")
    @Builder.Default
    private Integer topK = 5;

    @DecimalMin(value = "-1.0", message = "minScore must be at least -1.0")
    @DecimalMax(value = "1.0", message = "minScore must not exceed 1.0")
    private Double minScore;

    private String documentType;

    private String legalStatus;

    private Map<DateRole, LocalDate> dateFacts;

    private DateRole preferredDateRole;

    private String proceedingType;

    private String jurisdiction;

    @AssertTrue(message = "applyTemporalFiltering cannot be false; temporal evaluation is mandatory for legal queries")
    private Boolean applyTemporalFiltering;
}
