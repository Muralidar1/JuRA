package com.jura.jura_backend.dto.chat;

import com.jura.jura_backend.dto.rag.CitationResponse;
import com.jura.jura_backend.dto.rag.RagClaimDto;
import com.jura.jura_backend.dto.rag.RagEvidenceDto;
import com.jura.jura_backend.dto.rag.RagRetrievalMetadataDto;
import com.jura.jura_backend.dto.rag.RagUncertaintyDto;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.ArrayList;
import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class ChatResponse {

    private ChatMessageResponse message;

    private String status;

    private String disclaimer;

    @Builder.Default
    private List<RagClaimDto> claims = new ArrayList<>();

    private RagUncertaintyDto uncertainty;

    private RagRetrievalMetadataDto retrievalMetadata;

    @Builder.Default
    private List<RagEvidenceDto> evidence = new ArrayList<>();

    @Builder.Default
    private List<CitationResponse> citations = new ArrayList<>();
}
