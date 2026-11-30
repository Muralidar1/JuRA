package com.jura.jura_backend.service;

import com.jura.jura_backend.dto.corpus.ChunkSearchRequest;
import com.jura.jura_backend.dto.corpus.ChunkSearchResponse;
import com.jura.jura_backend.dto.corpus.ChunkSearchResponse.ChunkSearchHit;
import com.jura.jura_backend.entity.LegalChunk;
import com.jura.jura_backend.exception.InvalidRequestException;
import com.jura.jura_backend.repository.LegalChunkRepository;
import com.jura.jura_backend.repository.LegalChunkRepository.FullTextChunkHitProjection;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

@Service
@RequiredArgsConstructor
public class ChunkSearchService {

    private static final String SEARCH_CONFIG = "english";
    private static final Pattern SECTION_PATTERN = Pattern.compile(
            "\\b(?:sections?|secs?\\.?|s\\.?)\\s+(\\d+[A-Za-z]?(?:\\([A-Za-z0-9]+\\))*)",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern RULE_PATTERN = Pattern.compile(
            "\\b(?:rules?|r\\.?)\\s+(\\d+[A-Za-z]?(?:\\([A-Za-z0-9]+\\))*)",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern ARTICLE_PATTERN = Pattern.compile(
            "\\b(?:articles?|arts?\\.?)\\s+(\\d+[A-Za-z]?(?:\\([A-Za-z0-9]+\\))*)",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern SCHEDULE_PATTERN = Pattern.compile(
            "\\b(?:(first|second|third|fourth|fifth)\\s+schedule|schedule\\s+(?:no\\.?\\s*)?([IVX]+|\\d+))\\b",
            Pattern.CASE_INSENSITIVE
    );
    private static final Map<String, String> ROMAN_TO_INT = Map.of(
            "I", "1", "II", "2", "III", "3", "IV", "4", "V", "5",
            "VI", "6", "VII", "7", "VIII", "8", "IX", "9", "X", "10"
    );
    private static final Map<String, String> ORDINAL_TO_INT = Map.of(
            "FIRST", "1", "SECOND", "2", "THIRD", "3", "FOURTH", "4", "FIFTH", "5"
    );
    private static final Set<String> SECTION_COMPATIBLE_UNITS = Set.of("SECTION", "SUBSECTION", "CLAUSE");

    private final LegalChunkRepository legalChunkRepository;

    @Transactional(readOnly = true)
    public ChunkSearchResponse search(ChunkSearchRequest request) {
        if (request.getCorpusReleaseId() == null) {
            throw new InvalidRequestException("corpus_release_id is mandatory for full-text search");
        }
        if (request.getEligibleProvisionVersionIds() == null) {
            throw new InvalidRequestException("eligible_provision_version_ids is mandatory for full-text search");
        }
        if (request.getQuery() == null || request.getQuery().isBlank()) {
            throw new InvalidRequestException("query must not be blank");
        }

        List<UUID> eligibleIds = request.getEligibleProvisionVersionIds().stream()
                .distinct()
                .toList();
        if (eligibleIds.isEmpty()) {
            return ChunkSearchResponse.builder()
                    .corpusReleaseId(request.getCorpusReleaseId())
                    .searchConfig(SEARCH_CONFIG)
                    .totalHits(0)
                    .results(List.of())
                    .build();
        }

        int limit = request.getLimit() != null ? Math.min(Math.max(request.getLimit(), 1), 50) : 10;
        String normalizedQuery = request.getQuery().trim().replaceAll("\\s+", " ");
        QueryNormalization normalized = normalizeQueryAndExtractIdentifiers(normalizedQuery);

        // 1. Exact legal identifier metadata matches (separate signal; never assigned a synthetic FTS rank or score)
        Map<String, ChunkSearchHit> exactByChunkId = new LinkedHashMap<>();
        if (!normalized.identifiers().isEmpty()) {
            Set<String> candidateNumbers = new LinkedHashSet<>();
            for (ExtractedIdentifier ident : normalized.identifiers()) {
                candidateNumbers.add(ident.number());
                int parenIdx = ident.number().indexOf('(');
                if (parenIdx > 0) {
                    candidateNumbers.add(ident.number().substring(0, parenIdx));
                }
            }
            List<LegalChunk> metadataMatches = legalChunkRepository.findExactIdentifierMatches(
                    request.getCorpusReleaseId(),
                    eligibleIds,
                    candidateNumbers
            );
            for (LegalChunk chunk : metadataMatches) {
                if (exactByChunkId.size() >= limit) {
                    break;
                }
                String unitTypeName = chunk.getUnitType() != null ? chunk.getUnitType().name() : null;
                String matchedCanonical = matchChunkIdentifier(normalized.identifiers(), chunk.getSectionOrRule(), unitTypeName);
                if (matchedCanonical != null) {
                    exactByChunkId.putIfAbsent(chunk.getChunkId(), ChunkSearchHit.builder()
                            .chunkId(chunk.getChunkId())
                            .instrumentId(chunk.getInstrument() != null ? chunk.getInstrument().getId() : null)
                            .provisionId(chunk.getProvision() != null ? chunk.getProvision().getId() : null)
                            .provisionVersionId(chunk.getProvisionVersion() != null ? chunk.getProvisionVersion().getId() : null)
                            .documentId(chunk.getSourceDocument() != null ? chunk.getSourceDocument().getId() : null)
                            .sectionNumber(chunk.getSectionOrRule())
                            .unitType(unitTypeName)
                            .heading(chunk.getHeading())
                            .pageStart(chunk.getPageStart())
                            .pageEnd(chunk.getPageEnd())
                            .rank(null)
                            .score(null)
                            .exactIdentifierMatch(true)
                            .matchedIdentifier(matchedCanonical)
                            .build());
                }
            }
        }

        // 2. Genuine PostgreSQL full-text search hits on remaining meaningful terms (ranked strictly by ts_rank_cd)
        List<ChunkSearchHit> ftsHits = new ArrayList<>();
        if (!normalized.remainingFtsQuery().isBlank()) {
            List<FullTextChunkHitProjection> projections = legalChunkRepository.searchFullTextInReleaseAndVersions(
                    request.getCorpusReleaseId(),
                    eligibleIds,
                    normalized.remainingFtsQuery(),
                    limit
            );
            int rank = 1;
            for (FullTextChunkHitProjection p : projections) {
                double ftsScore = p.getScore() != null ? p.getScore() : 0.0;
                String matchedCanonical = normalized.identifiers().isEmpty()
                        ? null
                        : matchChunkIdentifier(normalized.identifiers(), p.getSectionOrRule(), p.getUnitType());
                ftsHits.add(ChunkSearchHit.builder()
                        .chunkId(p.getChunkId())
                        .instrumentId(p.getInstrumentId())
                        .provisionId(p.getProvisionId())
                        .provisionVersionId(p.getProvisionVersionId())
                        .documentId(p.getDocumentId())
                        .sectionNumber(p.getSectionOrRule())
                        .unitType(p.getUnitType())
                        .heading(p.getHeading())
                        .pageStart(p.getPageStart())
                        .pageEnd(p.getPageEnd())
                        .rank(rank++)
                        .score(ftsScore)
                        .exactIdentifierMatch(matchedCanonical != null)
                        .matchedIdentifier(matchedCanonical)
                        .build());
            }
        }

        return ChunkSearchResponse.builder()
                .corpusReleaseId(request.getCorpusReleaseId())
                .searchConfig(SEARCH_CONFIG)
                .totalHits(ftsHits.size())
                .results(ftsHits)
                .exactIdentifierMatches(new ArrayList<>(exactByChunkId.values()))
                .build();
    }

    static QueryNormalization normalizeQueryAndExtractIdentifiers(String query) {
        List<ExtractedIdentifier> identifiers = new ArrayList<>();
        Set<String> seen = new LinkedHashSet<>();
        String stripped = query;

        stripped = extractPattern(stripped, SECTION_PATTERN, "SECTION", identifiers, seen);
        stripped = extractPattern(stripped, RULE_PATTERN, "RULE", identifiers, seen);
        stripped = extractPattern(stripped, ARTICLE_PATTERN, "ARTICLE", identifiers, seen);
        stripped = extractSchedulePattern(stripped, identifiers, seen);

        String remainingFtsQuery = stripped.trim().replaceAll("\\s+", " ");
        return new QueryNormalization(identifiers, remainingFtsQuery);
    }

    private static String extractPattern(
            String text,
            Pattern pattern,
            String kind,
            List<ExtractedIdentifier> out,
            Set<String> seen
    ) {
        Matcher matcher = pattern.matcher(text);
        StringBuffer sb = new StringBuffer();
        while (matcher.find()) {
            String num = normalizeIdentifierNumber(matcher.group(1));
            String canonical = kind + ":" + num;
            if (seen.add(canonical)) {
                out.add(new ExtractedIdentifier(kind, num, canonical));
            }
            matcher.appendReplacement(sb, " ");
        }
        matcher.appendTail(sb);
        return sb.toString();
    }

    private static String extractSchedulePattern(
            String text,
            List<ExtractedIdentifier> out,
            Set<String> seen
    ) {
        Matcher matcher = SCHEDULE_PATTERN.matcher(text);
        StringBuffer sb = new StringBuffer();
        while (matcher.find()) {
            String ord = matcher.group(1);
            String schedNum = matcher.group(2);
            String num;
            if (ord != null) {
                num = ORDINAL_TO_INT.getOrDefault(ord.toUpperCase(Locale.ROOT), ord.toLowerCase(Locale.ROOT));
            } else {
                String upper = schedNum.toUpperCase(Locale.ROOT);
                num = ROMAN_TO_INT.getOrDefault(upper, normalizeIdentifierNumber(schedNum));
            }
            String canonical = "SCHEDULE:" + num;
            if (seen.add(canonical)) {
                out.add(new ExtractedIdentifier("SCHEDULE", num, canonical));
            }
            matcher.appendReplacement(sb, " ");
        }
        matcher.appendTail(sb);
        return sb.toString();
    }

    private static String normalizeIdentifierNumber(String raw) {
        return raw.trim().replaceAll("\\s+", "").toLowerCase(Locale.ROOT);
    }

    private static String matchChunkIdentifier(
            List<ExtractedIdentifier> identifiers,
            String sectionOrRule,
            String unitType
    ) {
        if (sectionOrRule == null || sectionOrRule.isBlank()) {
            return null;
        }
        String normSec = normalizeIdentifierNumber(sectionOrRule);
        String normUnit = unitType != null ? unitType.trim().toUpperCase(Locale.ROOT) : null;

        for (ExtractedIdentifier ident : identifiers) {
            boolean kindCompatible = normUnit == null
                    || normUnit.equals(ident.kind())
                    || ("SECTION".equals(ident.kind()) && SECTION_COMPATIBLE_UNITS.contains(normUnit));
            if (!kindCompatible) {
                continue;
            }
            int parenIdx = ident.number().indexOf('(');
            String identBase = parenIdx > 0 ? ident.number().substring(0, parenIdx) : ident.number();
            if (normSec.equals(ident.number()) || (parenIdx > 0 && normSec.equals(identBase))) {
                return ident.canonical();
            }
        }
        return null;
    }

    record ExtractedIdentifier(String kind, String number, String canonical) {}

    record QueryNormalization(List<ExtractedIdentifier> identifiers, String remainingFtsQuery) {}
}
