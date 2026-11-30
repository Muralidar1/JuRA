"""
app/retrieval/hybrid_retriever.py

Phase 8: Hybrid Retrieval Orchestrator implementing:
  1. Initial semantic retrieval (Qdrant)
  2. Initial full-text retrieval (PostgreSQL via Java)
  3. Reciprocal Rank Fusion (RRF): RRF_score(d) = sum(1 / (k + rank_i(d)))
  4. Exact legal identifier signal detection
  5. Controlled 1-hop reviewed relation expansion
  6. Duplicate resolution & origin tracking
  7. Final deterministic ranking & machine-readable RetrievalTrace
"""

from __future__ import annotations

import logging
from typing import Any, Optional, Sequence

from app.config.settings import Settings
from app.models.rag_contracts import RetrievedChunkEvidence
from app.retrieval.fulltext_client import FullTextHit, FullTextSearchClient
from app.retrieval.legal_identifier import extract_legal_identifiers, match_chunk_identifiers
from app.retrieval.relation_client import RelationExpandResult, RelationExpansionClient
from app.retrieval.retriever import SemanticRetriever
from app.utils.exceptions import DependencyUnavailableError

logger = logging.getLogger(__name__)


def reciprocal_rank_fusion(
    semantic_evidence: list[RetrievedChunkEvidence],
    fulltext_hits: list[FullTextHit],
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """
    Fuse semantic and full-text ranked lists using standard RRF:
      RRF_score(d) = sum(1 / (k + rank_i(d)))
    Preserves original ranks/scores, deduplicates by chunk_id, and uses deterministic
    tie-breaking: (-rrf_score, min_initial_rank, chunk_id).
    """
    if rrf_k <= 0:
        raise ValueError("rrf_k must be a positive integer")

    by_cid: dict[str, dict[str, Any]] = {}

    dedup_sem: list[RetrievedChunkEvidence] = []
    seen_sem: set[str] = set()
    for item in semantic_evidence:
        if item.chunk_id not in seen_sem:
            seen_sem.add(item.chunk_id)
            dedup_sem.append(item)

    dedup_fts: list[FullTextHit] = []
    seen_fts: set[str] = set()
    for hit in fulltext_hits:
        if hit.chunk_id not in seen_fts:
            seen_fts.add(hit.chunk_id)
            dedup_fts.append(hit)

    for idx, item in enumerate(dedup_sem, start=1):
        entry = by_cid.setdefault(
            item.chunk_id,
            {
                "chunk_id": item.chunk_id,
                "semantic_evidence": None,
                "fulltext_hit": None,
                "semantic_rank": None,
                "semantic_score": None,
                "full_text_rank": None,
                "full_text_score": None,
                "rrf_score": 0.0,
                "retrieval_origins": [],
            },
        )
        entry["semantic_evidence"] = item
        entry["semantic_rank"] = idx
        entry["semantic_score"] = item.score
        entry["rrf_score"] += 1.0 / (rrf_k + idx)
        if "semantic" not in entry["retrieval_origins"]:
            entry["retrieval_origins"].append("semantic")

    for idx, hit in enumerate(dedup_fts, start=1):
        entry = by_cid.setdefault(
            hit.chunk_id,
            {
                "chunk_id": hit.chunk_id,
                "semantic_evidence": None,
                "fulltext_hit": None,
                "semantic_rank": None,
                "semantic_score": None,
                "full_text_rank": None,
                "full_text_score": None,
                "rrf_score": 0.0,
                "retrieval_origins": [],
            },
        )
        entry["fulltext_hit"] = hit
        entry["full_text_rank"] = idx
        entry["full_text_score"] = hit.score
        entry["rrf_score"] += 1.0 / (rrf_k + idx)
        if "fulltext" not in entry["retrieval_origins"]:
            entry["retrieval_origins"].append("fulltext")

    def sort_key(e: dict[str, Any]) -> tuple[float, int, str]:
        ranks = [r for r in (e["semantic_rank"], e["full_text_rank"]) if r is not None]
        min_rank = min(ranks) if ranks else 10**9
        return (-round(e["rrf_score"], 12), min_rank, e["chunk_id"])

    fused = sorted(by_cid.values(), key=sort_key)
    for final_idx, entry in enumerate(fused, start=1):
        entry["initial_rank"] = final_idx
    return fused


class HybridRetriever:
    """Coordinates Phase 8 hybrid retrieval, RRF, exact identifier signals, and 1-hop relation expansion."""

    def __init__(
        self,
        settings: Settings,
        semantic_retriever: SemanticRetriever,
        fulltext_client: Optional[FullTextSearchClient] = None,
        relation_client: Optional[RelationExpansionClient] = None,
    ) -> None:
        self._settings = settings
        self._semantic = semantic_retriever
        self._fulltext = fulltext_client
        self._relation = relation_client

    def retrieve_hybrid(
        self,
        query: str,
        corpus_release_id: str,
        eligible_provision_version_ids: Optional[Sequence[str]] = None,
        top_k: Optional[int] = None,
        min_score: Optional[float] = None,
        filters: Optional[dict[str, Any]] = None,
        collection_name: Optional[str] = None,
        enable_relation_expansion: Optional[bool] = None,
    ) -> tuple[list[RetrievedChunkEvidence], list[str], int, list[str], dict[str, Any]]:
        cleaned_query = self._semantic.validate_query(query)
        cleaned_release_id = self._semantic.validate_corpus_release_id(corpus_release_id)
        semantic_k = self._settings.SEMANTIC_TOP_K or top_k or self._settings.RAG_TOP_K
        fulltext_k = self._settings.FULLTEXT_TOP_K
        final_limit = self._settings.FINAL_EVIDENCE_LIMIT or top_k or self._settings.RAG_TOP_K
        rrf_k = self._settings.RRF_K
        expand_relations = (
            enable_relation_expansion
            if enable_relation_expansion is not None
            else self._settings.RELATION_EXPANSION_ENABLED
        )
        max_expansions = self._settings.MAX_RELATION_EXPANSIONS

        # Strict non-bypassable eligibility guard
        if eligible_provision_version_ids is not None:
            eligible_list = [str(v).strip() for v in eligible_provision_version_ids if str(v).strip()]
            if not eligible_list:
                return [], [], 0, [], {
                    "retrieval_mode": "hybrid",
                    "rrf_k": rrf_k,
                    "max_relation_expansions": max_expansions,
                    "abstained": True,
                    "reason": "empty_eligible_provision_version_ids",
                }
        else:
            eligible_list = []

        eligible_set = set(eligible_list) if eligible_provision_version_ids is not None else None
        partial_failures: list[str] = []

        # Stage 1: Semantic retrieval
        semantic_evidence: list[RetrievedChunkEvidence] = []
        semantic_unhydrated: list[str] = []
        raw_semantic_hits = 0
        semantic_failed = False
        try:
            semantic_evidence, semantic_unhydrated, raw_semantic_hits = self._semantic.retrieve(
                query=cleaned_query,
                corpus_release_id=cleaned_release_id,
                top_k=semantic_k,
                min_score=min_score,
                filters=filters,
                collection_name=collection_name,
                eligible_provision_version_ids=eligible_provision_version_ids,
            )
        except DependencyUnavailableError as exc:
            semantic_failed = True
            partial_failures.append(f"semantic_retrieval_failed: {exc.message}")
            logger.warning("Semantic retrieval failed during hybrid run: %s", exc.message)

        # Stage 2: PostgreSQL full-text retrieval + independent exact legal identifier matches
        fulltext_hits: list[FullTextHit] = []
        exact_metadata_hits: list[FullTextHit] = []
        fulltext_failed = False
        if self._fulltext is not None and (eligible_set is None or len(eligible_list) > 0):
            try:
                fts_res = self._fulltext.search_chunks(
                    query=cleaned_query,
                    corpus_release_id=cleaned_release_id,
                    eligible_provision_version_ids=eligible_list,
                    limit=fulltext_k,
                )
                fulltext_hits = [
                    h for h in fts_res.results
                    if eligible_set is None or h.provision_version_id in eligible_set
                ]
                exact_metadata_hits = [
                    h for h in fts_res.exact_identifier_matches
                    if eligible_set is None or h.provision_version_id in eligible_set
                ]
            except DependencyUnavailableError as exc:
                fulltext_failed = True
                partial_failures.append(f"fulltext_retrieval_failed: {exc.message}")
                logger.warning("Full-text retrieval failed during hybrid run: %s", exc.message)

        if semantic_failed and fulltext_failed:
            raise DependencyUnavailableError(
                "Both semantic (Qdrant) and full-text (PostgreSQL) retrieval failed.",
                details={"partial_failures": partial_failures},
            )

        # Stage 3: Reciprocal Rank Fusion (strictly genuine semantic + genuine PostgreSQL FTS hits)
        fused = reciprocal_rank_fusion(semantic_evidence, fulltext_hits, rrf_k=rrf_k)

        # Hydrate any FTS-only or exact-identifier-only chunks via authoritative Java hydration
        fused_cids = {e["chunk_id"] for e in fused}
        exact_only_hits = [h for h in exact_metadata_hits if h.chunk_id not in fused_cids]
        fts_only_cids = [e["chunk_id"] for e in fused if e["semantic_evidence"] is None]
        exact_only_cids = [h.chunk_id for h in exact_only_hits]
        hydrate_cids = list(dict.fromkeys(fts_only_cids + exact_only_cids))

        hydrated_fts_records: dict[str, Any] = {}
        fts_unhydrated: list[str] = []
        if hydrate_cids and self._semantic._text_resolver is not None:
            hydration = self._semantic._text_resolver.resolve_chunks(hydrate_cids, cleaned_release_id)
            hydrated_fts_records = hydration.records_by_chunk_id
            fts_unhydrated = list(hydration.missing_chunk_ids)

        # Stage 4: Exact legal identifier signal & deterministic final-limit priority selection
        # Policy:
        #   1) Eligible, hydrated exact-identifier matches are prioritized first so a requested provision
        #      (e.g. "Section 34") cannot be truncated away by FINAL_EVIDENCE_LIMIT:
        #        a) Exact matches that also appeared in RRF (ordered by RRF, preserving genuine scores/ranks)
        #        b) Exact-only matches (ordered by (matched_identifier, chunk_id), rrf_score=None, no fake ranks)
        #   2) Remaining slots up to final_limit are filled by non-exact RRF results in RRF order.
        extracted_identifiers = extract_legal_identifiers(cleaned_query)
        exact_by_cid: dict[str, FullTextHit] = {h.chunk_id: h for h in exact_metadata_hits}
        exact_identifier_matches: list[dict[str, Any]] = []

        fused_exact_candidates: list[RetrievedChunkEvidence] = []
        fused_non_exact_candidates: list[RetrievedChunkEvidence] = []
        duplicate_origins: dict[str, list[str]] = {}

        for entry in fused:
            cid = entry["chunk_id"]
            if len(entry["retrieval_origins"]) > 1:
                duplicate_origins[cid] = list(entry["retrieval_origins"])

            sem_ev: Optional[RetrievedChunkEvidence] = entry["semantic_evidence"]
            fts_hit: Optional[FullTextHit] = entry["fulltext_hit"]

            if sem_ev is not None:
                ev = sem_ev
            else:
                rec = hydrated_fts_records.get(cid)
                if rec is None or not rec.chunk_text.strip():
                    if cid not in fts_unhydrated:
                        fts_unhydrated.append(cid)
                    continue
                if eligible_set is not None and rec.provision_version_id not in eligible_set:
                    fts_unhydrated.append(cid)
                    continue
                ev = RetrievedChunkEvidence(
                    chunk_id=cid,
                    point_id=cid,
                    score=entry["rrf_score"],
                    instrument_id=rec.instrument_id or (fts_hit.instrument_id if fts_hit else None),
                    provision_id=rec.provision_id or (fts_hit.provision_id if fts_hit else None),
                    provision_version_id=rec.provision_version_id or (fts_hit.provision_version_id if fts_hit else None),
                    document_id=rec.document_id or (fts_hit.document_id if fts_hit else None),
                    corpus_release_id=cleaned_release_id,
                    section_number=rec.section_number or (fts_hit.section_number if fts_hit else None),
                    heading=rec.heading or (fts_hit.heading if fts_hit else None),
                    page_start=rec.page_start or (fts_hit.page_start if fts_hit else None),
                    page_end=rec.page_end or (fts_hit.page_end if fts_hit else None),
                    text=rec.chunk_text,
                    text_resolved=True,
                )

            id_signal = match_chunk_identifiers(
                extracted_identifiers,
                section_number=ev.section_number,
                heading=ev.heading,
                unit_type=fts_hit.unit_type if fts_hit else None,
            )
            exact_meta = exact_by_cid.get(cid)
            if not id_signal.matched and (
                (fts_hit is not None and fts_hit.exact_identifier_match) or exact_meta is not None
            ):
                ident_val = (
                    exact_meta.matched_identifier
                    if exact_meta is not None
                    else fts_hit.matched_identifier
                )
                id_signal = id_signal.model_copy(
                    update={
                        "matched": True,
                        "matched_identifier": ident_val,
                        "matched_fields": ["section_number"],
                    }
                )
            if id_signal.matched:
                exact_identifier_matches.append({
                    "chunk_id": cid,
                    "canonical_identifier": id_signal.matched_identifier,
                    "matched_identifier": id_signal.matched_identifier,
                    "matched_fields": id_signal.matched_fields,
                    "exact_match_reason": "exact_metadata_match" if exact_meta is not None else "chunk_metadata_match",
                })
                fused_exact_candidates.append(
                    ev.model_copy(
                        update={
                            "score": entry["rrf_score"],
                            "semantic_rank": entry["semantic_rank"],
                            "semantic_score": entry["semantic_score"],
                            "full_text_rank": entry["full_text_rank"],
                            "full_text_score": entry["full_text_score"],
                            "rrf_score": entry["rrf_score"],
                            "exact_identifier_match": True,
                            "matched_identifier": id_signal.matched_identifier,
                            "initial_rank": entry["initial_rank"],
                            "expansion_depth": 0,
                            "retrieval_origins": list(entry["retrieval_origins"]),
                            "retrieval_reason": "exact_identifier_priority",
                        }
                    )
                )
            else:
                fused_non_exact_candidates.append(
                    ev.model_copy(
                        update={
                            "score": entry["rrf_score"],
                            "semantic_rank": entry["semantic_rank"],
                            "semantic_score": entry["semantic_score"],
                            "full_text_rank": entry["full_text_rank"],
                            "full_text_score": entry["full_text_score"],
                            "rrf_score": entry["rrf_score"],
                            "exact_identifier_match": False,
                            "matched_identifier": None,
                            "initial_rank": entry["initial_rank"],
                            "expansion_depth": 0,
                            "retrieval_origins": list(entry["retrieval_origins"]),
                            "retrieval_reason": "initial_hybrid_rrf",
                        }
                    )
                )

        # Build eligible, hydrated exact-only candidates in deterministic (matched_identifier, chunk_id) order
        sorted_exact_only = sorted(
            exact_only_hits,
            key=lambda h: (h.matched_identifier or "", h.chunk_id),
        )
        exact_only_candidates: list[RetrievedChunkEvidence] = []
        seen_exact_only_cids: set[str] = set()
        for hit in sorted_exact_only:
            if hit.chunk_id in seen_exact_only_cids:
                continue
            rec = hydrated_fts_records.get(hit.chunk_id)
            if rec is None or not rec.chunk_text.strip():
                if hit.chunk_id not in fts_unhydrated:
                    fts_unhydrated.append(hit.chunk_id)
                continue
            if eligible_set is not None and rec.provision_version_id not in eligible_set:
                if hit.chunk_id not in fts_unhydrated:
                    fts_unhydrated.append(hit.chunk_id)
                continue
            seen_exact_only_cids.add(hit.chunk_id)
            exact_identifier_matches.append({
                "chunk_id": hit.chunk_id,
                "canonical_identifier": hit.matched_identifier,
                "matched_identifier": hit.matched_identifier,
                "matched_fields": ["section_number"],
                "exact_match_reason": "exact_metadata_match",
            })
            exact_only_candidates.append(
                RetrievedChunkEvidence(
                    chunk_id=hit.chunk_id,
                    point_id=hit.chunk_id,
                    score=0.0,
                    instrument_id=rec.instrument_id or hit.instrument_id,
                    provision_id=rec.provision_id or hit.provision_id,
                    provision_version_id=rec.provision_version_id or hit.provision_version_id,
                    document_id=rec.document_id or hit.document_id,
                    corpus_release_id=cleaned_release_id,
                    section_number=rec.section_number or hit.section_number,
                    heading=rec.heading or hit.heading,
                    page_start=rec.page_start or hit.page_start,
                    page_end=rec.page_end or hit.page_end,
                    text=rec.chunk_text,
                    text_resolved=True,
                    semantic_rank=None,
                    semantic_score=None,
                    full_text_rank=None,
                    full_text_score=None,
                    rrf_score=None,
                    exact_identifier_match=True,
                    matched_identifier=hit.matched_identifier,
                    initial_rank=None,
                    expansion_depth=0,
                    retrieval_origins=["exact_identifier"],
                    retrieval_reason="exact_identifier_priority",
                )
            )

        initial_evidence: list[RetrievedChunkEvidence] = []
        seen_initial_cids: set[str] = set()
        for cand in fused_exact_candidates + exact_only_candidates + fused_non_exact_candidates:
            if len(initial_evidence) >= final_limit:
                break
            if cand.chunk_id in seen_initial_cids:
                continue
            seen_initial_cids.add(cand.chunk_id)
            initial_evidence.append(
                cand.model_copy(update={"final_rank": len(initial_evidence) + 1})
            )

        # Stage 5 & 6: Controlled 1-hop relation expansion + deduplication
        linked_evidence: list[RetrievedChunkEvidence] = []
        inspected_relations: list[dict[str, Any]] = []
        linked_excluded: list[dict[str, Any]] = []
        initial_chunk_ids = {ev.chunk_id for ev in initial_evidence}

        if expand_relations and max_expansions > 0 and self._relation is not None and initial_evidence:
            source_prov_ids = list(dict.fromkeys(
                ev.provision_id for ev in initial_evidence if ev.provision_id
            ))
            if source_prov_ids:
                try:
                    rel_res: RelationExpandResult = self._relation.expand_relations(
                        corpus_release_id=cleaned_release_id,
                        eligible_provision_version_ids=eligible_list,
                        source_provision_ids=source_prov_ids,
                        max_expansions=max_expansions,
                    )
                    inspected_relations = [r.model_dump() for r in rel_res.inspected_relations]
                    for r in rel_res.inspected_relations:
                        if not r.included:
                            linked_excluded.append({
                                "relation_id": r.relation_id,
                                "relation_type": r.relation_type,
                                "target_provision_id": r.target_provision_id,
                                "exclusion_reason": r.exclusion_reason,
                            })

                    candidate_linked = []
                    seen_linked_cids: set[str] = set()
                    for lc in rel_res.linked_chunks:
                        if lc.chunk_id in initial_chunk_ids:
                            linked_excluded.append({
                                "chunk_id": lc.chunk_id,
                                "relation_id": lc.relation_id,
                                "relation_type": lc.relation_type,
                                "exclusion_reason": "ALREADY_IN_INITIAL_RESULTS",
                            })
                            continue
                        if lc.chunk_id in seen_linked_cids:
                            linked_excluded.append({
                                "chunk_id": lc.chunk_id,
                                "relation_id": lc.relation_id,
                                "relation_type": lc.relation_type,
                                "exclusion_reason": "DUPLICATE_LINKED_EVIDENCE",
                            })
                            continue
                        if eligible_set is not None and lc.provision_version_id not in eligible_set:
                            linked_excluded.append({
                                "chunk_id": lc.chunk_id,
                                "relation_id": lc.relation_id,
                                "relation_type": lc.relation_type,
                                "exclusion_reason": "LINKED_VERSION_INELIGIBLE",
                            })
                            continue
                        if len(candidate_linked) >= max_expansions:
                            linked_excluded.append({
                                "chunk_id": lc.chunk_id,
                                "relation_id": lc.relation_id,
                                "relation_type": lc.relation_type,
                                "exclusion_reason": "EXPANSION_LIMIT_REACHED",
                            })
                            continue
                        seen_linked_cids.add(lc.chunk_id)
                        candidate_linked.append(lc)

                    if candidate_linked and self._semantic._text_resolver is not None:
                        linked_cids = [lc.chunk_id for lc in candidate_linked]
                        linked_hydration = self._semantic._text_resolver.resolve_chunks(
                            linked_cids, cleaned_release_id
                        )
                        for lc in candidate_linked:
                            rec = linked_hydration.records_by_chunk_id.get(lc.chunk_id)
                            if rec is None or not rec.chunk_text.strip():
                                linked_excluded.append({
                                    "chunk_id": lc.chunk_id,
                                    "relation_id": lc.relation_id,
                                    "exclusion_reason": "LINKED_CHUNK_UNHYDRATED",
                                })
                                continue
                            if eligible_set is not None and rec.provision_version_id not in eligible_set:
                                linked_excluded.append({
                                    "chunk_id": lc.chunk_id,
                                    "relation_id": lc.relation_id,
                                    "exclusion_reason": "LINKED_VERSION_INELIGIBLE",
                                })
                                continue
                            linked_evidence.append(
                                RetrievedChunkEvidence(
                                    chunk_id=lc.chunk_id,
                                    point_id=lc.point_id or lc.chunk_id,
                                    score=0.0,
                                    rrf_score=None,  # Relation-only evidence did not participate in RRF; never fabricate a score
                                    instrument_id=rec.instrument_id or lc.instrument_id,
                                    provision_id=rec.provision_id or lc.provision_id,
                                    provision_version_id=rec.provision_version_id or lc.provision_version_id,
                                    document_id=rec.document_id or lc.document_id,
                                    corpus_release_id=cleaned_release_id,
                                    section_number=rec.section_number or lc.section_number,
                                    heading=rec.heading or lc.heading,
                                    page_start=rec.page_start or lc.page_start,
                                    page_end=rec.page_end or lc.page_end,
                                    text=rec.chunk_text,
                                    text_resolved=True,
                                    final_rank=len(initial_evidence) + len(linked_evidence) + 1,
                                    expansion_depth=lc.expansion_depth,
                                    relation_type=lc.relation_type,
                                    relation_id=lc.relation_id,
                                    source_provision_id=lc.source_provision_id,
                                    retrieval_origins=["relation_expansion"],
                                    retrieval_reason=lc.reason,
                                )
                            )
                except DependencyUnavailableError as exc:
                    partial_failures.append(f"relation_expansion_failed: {exc.message}")
                    logger.warning("Relation expansion failed during hybrid run: %s", exc.message)

        # Stage 7: Final deterministic ordering:
        #   1) Initial fused results ordered by (-round(rrf_score, 12), min_initial_rank, chunk_id)
        #   2) 1-hop relation-expanded results ordered deterministically by (relation_type, relation_id, chunk_index)
        #      with rrf_score=None and expansion_depth=1.
        final_evidence = initial_evidence + linked_evidence
        all_unhydrated = list(dict.fromkeys(semantic_unhydrated + fts_unhydrated))

        retrieval_trace: dict[str, Any] = {
            "retrieval_mode": "hybrid",
            "configuration": {
                "semantic_top_k": semantic_k,
                "fulltext_top_k": fulltext_k,
                "rrf_k": rrf_k,
                "final_evidence_limit": final_limit,
                "relation_expansion_enabled": expand_relations,
                "max_relation_expansions": max_expansions,
            },
            "initial_semantic_results": [
                {"chunk_id": e.chunk_id, "rank": i + 1, "score": e.score, "provision_version_id": e.provision_version_id}
                for i, e in enumerate(semantic_evidence)
            ],
            "initial_fulltext_results": [
                {"chunk_id": h.chunk_id, "rank": h.rank, "score": h.score, "provision_version_id": h.provision_version_id}
                for h in fulltext_hits
            ],
            "fused_results": [
                {
                    "chunk_id": e["chunk_id"],
                    "initial_rank": e["initial_rank"],
                    "rrf_score": e["rrf_score"],
                    "semantic_rank": e["semantic_rank"],
                    "semantic_score": e["semantic_score"],
                    "full_text_rank": e["full_text_rank"],
                    "full_text_score": e["full_text_score"],
                    "retrieval_origins": e["retrieval_origins"],
                }
                for e in fused
            ],
            "exact_identifier_matches": exact_identifier_matches,
            "relations_inspected": inspected_relations,
            "linked_evidence_included": [
                {
                    "chunk_id": ev.chunk_id,
                    "provision_id": ev.provision_id,
                    "provision_version_id": ev.provision_version_id,
                    "source_provision_id": ev.source_provision_id,
                    "relation_id": ev.relation_id,
                    "relation_type": ev.relation_type,
                    "expansion_depth": ev.expansion_depth,
                    "rrf_score": ev.rrf_score,
                    "retrieval_reason": ev.retrieval_reason,
                }
                for ev in linked_evidence
            ],
            "linked_evidence_excluded": linked_excluded,
            "duplicate_evidence_origins": duplicate_origins,
            "partial_failures": partial_failures,
            "final_ranked_evidence": [
                {
                    "chunk_id": ev.chunk_id,
                    "final_rank": ev.final_rank,
                    "provision_version_id": ev.provision_version_id,
                    "rrf_score": ev.rrf_score,
                    "semantic_rank": ev.semantic_rank,
                    "semantic_score": ev.semantic_score,
                    "full_text_rank": ev.full_text_rank,
                    "full_text_score": ev.full_text_score,
                    "exact_identifier_match": ev.exact_identifier_match,
                    "matched_identifier": ev.matched_identifier,
                    "expansion_depth": ev.expansion_depth,
                    "relation_id": ev.relation_id,
                    "relation_type": ev.relation_type,
                    "source_provision_id": ev.source_provision_id,
                    "retrieval_origins": ev.retrieval_origins,
                    "retrieval_reason": ev.retrieval_reason,
                }
                for ev in final_evidence
            ],
        }

        return final_evidence, all_unhydrated, raw_semantic_hits + len(fulltext_hits), partial_failures, retrieval_trace
