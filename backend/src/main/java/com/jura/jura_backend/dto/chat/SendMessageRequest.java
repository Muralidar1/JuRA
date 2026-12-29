package com.jura.jura_backend.dto.chat;

import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class SendMessageRequest {

    @NotBlank(message = "Message content is required")
    private String content;

    private UUID corpusReleaseId;

    @Min(value = 1, message = "Limit must be at least 1")
    @Max(value = 50, message = "Limit must not exceed 50")
    @Builder.Default
    private Integer limit = 5;

    @DecimalMin(value = "-1.0", message = "minScore must be at least -1.0")
    @DecimalMax(value = "1.0", message = "minScore must not exceed 1.0")
    private Double minScore;

    private String documentType;

    private String legalStatus;
}
