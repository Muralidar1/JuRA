package com.jura.jura_backend.dto.rag;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class CitationResponse {

    private String chunkId;
    private String documentId;
    private String provisionId;
    private String provisionVersionId;
    private String corpusReleaseId;
    private String documentTitle;
    private String articleOrSection;
    private String heading;
    private Integer page;
    private Integer pageEnd;
    private String legalStatus;
    private Double score;
    private String source;
    private String sourceUrl;

    public static CitationResponse fromRagEvidence(RagEvidenceDto evidence) {
        if (evidence == null) {
            return null;
        }
        return CitationResponse.builder()
                .chunkId(evidence.getChunkId())
                .documentId(evidence.getDocumentId())
                .provisionId(evidence.getProvisionId())
                .provisionVersionId(evidence.getProvisionVersionId())
                .corpusReleaseId(evidence.getCorpusReleaseId())
                .articleOrSection(evidence.getSectionNumber())
                .heading(evidence.getHeading())
                .page(evidence.getPageStart())
                .pageEnd(evidence.getPageEnd())
                .legalStatus(evidence.getLegalStatus())
                .score(evidence.getScore())
                .build();
    }

    public static CitationResponse fromRagCitation(RagCitationDto dto) {
        if (dto == null) {
            return null;
        }
        return CitationResponse.builder()
                .documentTitle(dto.getDocumentTitle())
                .articleOrSection(dto.getArticleOrSection())
                .page(dto.getPage())
                .source(dto.getSource())
                .sourceUrl(dto.getSourceUrl())
                .build();
    }
}
