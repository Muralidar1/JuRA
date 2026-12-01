package com.jura.jura_backend.dto.rag;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@JsonIgnoreProperties(ignoreUnknown = true)
public class QuotationReferenceDto {

    @JsonProperty("evidence_id")
    private String evidenceId;

    @JsonProperty("quoted_text")
    private String quotedText;

    @JsonProperty("start_offset")
    private Integer startOffset;

    @JsonProperty("end_offset")
    private Integer endOffset;

    @JsonProperty("quotation_validation_status")
    private String quotationValidationStatus;

    @JsonProperty("validation_reason")
    private String validationReason;
}
