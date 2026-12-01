"""
app/rag/rag_service.py

Phase 5 Basic RAG orchestrator:
  Question -> Query Validation -> Semantic Retrieval -> Context Builder
  -> Configurable LLM Provider -> Backend Claim/Citation Validation -> BasicRagResponse
"""

from __future__ import annotations

import logging
from typing import Optional

from app.config.settings import Settings
from app.generation.llm_provider import LlmProvider, build_llm_provider
from app.models.rag_contracts import (
    BasicRagRequest,
    BasicRagResponse,
    RetrievalMetadata,
    UncertaintyInfo,
)
from app.rag.idempotency import QueryIdempotencyStore, compute_request_fingerprint
from app.rag.prompt_builder import build_context_from_evidence, build_rag_prompts
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.retriever import SemanticRetriever
from app.utils.exceptions import JuraServiceError
from app.validation.claim_validator import parse_and_validate_llm_output

logger = logging.getLogger(__name__)


class BasicRagService:
    """Orchestrates the Phase 5 basic RAG pipeline with structured failure handling."""

    def __init__(
        self,
        settings: Settings,
        retriever: SemanticRetriever,
        llm_provider: Optional[LlmProvider] = None,
        idempotency_store: Optional[QueryIdempotencyStore] = None,
        hybrid_retriever: Optional[HybridRetriever] = None,
    ) -> None:
        self._settings = settings
        self._retriever = retriever
        self._llm_provider = llm_provider
        self._idempotency_store = idempotency_store
        self._hybrid_retriever = hybrid_retriever

    def _get_llm_provider(self) -> LlmProvider:
        if self._llm_provider is not None:
            return self._llm_provider
        self._llm_provider = build_llm_provider(self._settings)
        return self._llm_provider

    def answer_question(
        self,
        request: BasicRagRequest,
        collection_name: Optional[str] = None,
    ) -> BasicRagResponse:
        """Execute the end-to-end Phase 5/6 RAG pipeline with idempotency protection."""
        qid = request.query_id.strip() if isinstance(request.query_id, str) and request.query_id.strip() else None
        if qid is not None and self._idempotency_store is not None:
            fingerprint = compute_request_fingerprint(request)
            cached, owner_token = self._idempotency_store.acquire_or_wait(
                qid,
                fingerprint,
                wait_timeout_seconds=self._settings.REQUEST_TIMEOUT_SECONDS,
            )
            if cached is not None or owner_token is None:
                assert cached is not None
                return cached
            try:
                response = self._execute_pipeline(request, collection_name=collection_name)
                self._idempotency_store.complete(qid, fingerprint, owner_token, response)
                return response
            except Exception:
                self._idempotency_store.abort(qid, owner_token)
                raise

        return self._execute_pipeline(request, collection_name=collection_name)

    def _execute_pipeline(
        self,
        request: BasicRagRequest,
        collection_name: Optional[str] = None,
    ) -> BasicRagResponse:
        cleaned_query = self._retriever.validate_query(request.query)
        effective_top_k = request.top_k if request.top_k is not None else self._settings.RAG_TOP_K
        effective_min_score = (
            request.min_score if request.min_score is not None else self._settings.RAG_MIN_SCORE
        )

        # 1. Retrieval (semantic-only baseline OR Phase 8 hybrid RRF + relation expansion)
        cleaned_release_id = self._retriever.validate_corpus_release_id(request.corpus_release_id)
        use_hybrid = (
            self._hybrid_retriever is not None
            and (
                request.retrieval_mode == "hybrid"
                or (request.retrieval_mode is None and self._settings.HYBRID_RETRIEVAL_ENABLED)
            )
        )
        partial_failures: list[str] = []
        retrieval_trace: Optional[dict] = None
        retrieval_mode = "hybrid" if use_hybrid else "semantic_only"

        if use_hybrid:
            assert self._hybrid_retriever is not None
            (
                evidence,
                unhydrated_chunk_ids,
                raw_hit_count,
                partial_failures,
                retrieval_trace,
            ) = self._hybrid_retriever.retrieve_hybrid(
                query=cleaned_query,
                corpus_release_id=cleaned_release_id,
                eligible_provision_version_ids=request.eligible_provision_version_ids,
                top_k=effective_top_k,
                min_score=effective_min_score,
                filters=request.filters,
                collection_name=collection_name,
                enable_relation_expansion=request.enable_relation_expansion,
            )
        else:
            retrieve_kwargs: dict[str, object] = {
                "query": cleaned_query,
                "corpus_release_id": cleaned_release_id,
                "top_k": effective_top_k,
                "min_score": effective_min_score,
                "filters": request.filters,
                "collection_name": collection_name,
            }
            if request.eligible_provision_version_ids is not None:
                retrieve_kwargs["eligible_provision_version_ids"] = request.eligible_provision_version_ids
            evidence, unhydrated_chunk_ids, raw_hit_count = self._retriever.retrieve(**retrieve_kwargs)  # type: ignore[arg-type]

        # 2. Handle no hydrated evidence without calling LLM
        if not evidence:
            missing_reasons = (
                [
                    f"Retrieved {len(unhydrated_chunk_ids)} chunk(s) could not be hydrated from authoritative storage: {unhydrated_chunk_ids}"
                ]
                if unhydrated_chunk_ids
                else ["No matching legal provisions met the retrieval relevance threshold."]
            )
            return BasicRagResponse(
                query_id=request.query_id,
                query=cleaned_query,
                status="INSUFFICIENT_EVIDENCE",
                answer_summary=(
                    "No sufficiently grounded and hydrated legal evidence was available for this query. "
                    "Unable to generate a grounded summary."
                ),
                claims=[],
                uncertainty=UncertaintyInfo(
                    insufficient_evidence=True,
                    missing_information=missing_reasons,
                    notes=["Abstained before LLM generation because no hydrated evidence was available."],
                ),
                retrieval_metadata=RetrievalMetadata(
                    top_k=effective_top_k,
                    min_score=effective_min_score,
                    retrieved_count=raw_hit_count,
                    filtered_count=len(unhydrated_chunk_ids),
                    unhydrated_chunk_ids=unhydrated_chunk_ids,
                    corpus_release_id=cleaned_release_id,
                    retrieval_mode=retrieval_mode,
                    rrf_k=self._settings.RRF_K if use_hybrid else None,
                    max_relation_expansions=self._settings.MAX_RELATION_EXPANSIONS if use_hybrid else None,
                    partial_failures=partial_failures,
                    retrieval_trace=retrieval_trace,
                ),
                evidence=[],
            )

        # 3. Build token-budgeted context
        built_context = build_context_from_evidence(
            evidence=evidence,
            token_budget=self._settings.RAG_CONTEXT_TOKEN_BUDGET,
        )

        if not built_context.included_chunks:
            return BasicRagResponse(
                query_id=request.query_id,
                query=cleaned_query,
                status="FAILED",
                answer_summary=(
                    "Retrieved evidence exceeded the configured context token budget; "
                    "no chunks could fit into the prompt context."
                ),
                error_code="CONTEXT_OVERFLOW",
                error_message="Retrieved evidence exceeded the configured context token budget.",
                claims=[],
                uncertainty=UncertaintyInfo(
                    insufficient_evidence=True,
                    missing_information=["Context token budget too small for retrieved evidence."],
                    notes=["Context overflow prevented LLM generation."],
                ),
                retrieval_metadata=RetrievalMetadata(
                    top_k=effective_top_k,
                    min_score=effective_min_score,
                    retrieved_count=raw_hit_count,
                    filtered_count=len(evidence) + len(unhydrated_chunk_ids),
                    context_chunk_ids=[],
                    excluded_for_budget_ids=built_context.excluded_for_budget_ids,
                    unhydrated_chunk_ids=unhydrated_chunk_ids,
                    estimated_context_tokens=0,
                    context_overflow=True,
                    corpus_release_id=cleaned_release_id,
                ),
                evidence=evidence,
            )

        # 4. Call configurable LLM provider & validate citations
        provider = self._get_llm_provider()
        system_prompt, user_prompt = build_rag_prompts(cleaned_query, built_context)

        try:
            raw_llm_output = provider.generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                timeout_seconds=self._settings.REQUEST_TIMEOUT_SECONDS,
            )
            validated = parse_and_validate_llm_output(
                raw_text=raw_llm_output,
                allowed_evidence_ids=built_context.included_chunk_ids,
                evidence_items=built_context.included_chunks,
                expected_corpus_release_id=cleaned_release_id,
                eligible_provision_version_ids=request.eligible_provision_version_ids,
            )
        except JuraServiceError as exc:
            logger.warning("RAG generation/validation failed [%s]: %s", exc.error_code, exc.message)
            return BasicRagResponse(
                query_id=request.query_id,
                query=cleaned_query,
                status="FAILED",
                answer_summary=f"RAG generation failed ({exc.error_code}): {exc.message}",
                error_code=exc.error_code,
                error_message=exc.message,
                claims=[],
                uncertainty=UncertaintyInfo(
                    insufficient_evidence=True,
                    missing_information=[exc.message],
                    notes=[f"Error code: {exc.error_code}"],
                ),
                retrieval_metadata=RetrievalMetadata(
                    top_k=effective_top_k,
                    min_score=effective_min_score,
                    retrieved_count=raw_hit_count,
                    filtered_count=len(evidence) + len(unhydrated_chunk_ids),
                    context_chunk_ids=built_context.included_chunk_ids,
                    excluded_for_budget_ids=built_context.excluded_for_budget_ids,
                    unhydrated_chunk_ids=unhydrated_chunk_ids,
                    estimated_context_tokens=built_context.estimated_tokens,
                    context_overflow=built_context.context_overflow,
                    provider=provider.provider_name,
                    model_name=provider.model_name,
                    corpus_release_id=cleaned_release_id,
                ),
                evidence=built_context.included_chunks,
            )

        if unhydrated_chunk_ids:
            validated.uncertainty.missing_information.append(
                f"Excluded {len(unhydrated_chunk_ids)} unhydrated chunk(s): {unhydrated_chunk_ids}"
            )
            validated.uncertainty.notes.append(
                "Partial hydration: some retrieved chunks lacked authoritative text and were excluded."
            )

        if partial_failures:
            validated.uncertainty.notes.append(
                f"Partial retrieval failure(s): {partial_failures}"
            )

        if validated.status in {"NEEDS_FACTS", "OUT_OF_SCOPE", "CONFLICT"}:
            final_status = validated.status
        elif validated.validation_summary.validated_claims == 0 and validated.validation_summary.partially_supported_claims == 0:
            final_status = "INSUFFICIENT_EVIDENCE"
        elif (
            validated.uncertainty.insufficient_evidence
            or validated.uncertainty.rejected_evidence_ids
            or validated.validation_summary.invalid_quotations > 0
            or validated.validation_summary.unsupported_claims > 0
            or validated.validation_summary.invalid_reference_claims > 0
            or validated.validation_summary.requires_review_claims > 0
            or validated.validation_summary.partially_supported_claims > 0
            or built_context.context_overflow
            or bool(unhydrated_chunk_ids)
        ):
            final_status = "PARTIAL_EVIDENCE"
        else:
            final_status = "ANSWERED"

        return BasicRagResponse(
            query_id=request.query_id,
            query=cleaned_query,
            status=final_status,
            answer_summary=validated.answer_summary,
            claims=validated.claims,
            citations=validated.citations,
            validation_summary=validated.validation_summary,
            uncertainty=validated.uncertainty,
            retrieval_metadata=RetrievalMetadata(
                top_k=effective_top_k,
                min_score=effective_min_score,
                retrieved_count=raw_hit_count,
                filtered_count=len(evidence) + len(unhydrated_chunk_ids),
                context_chunk_ids=built_context.included_chunk_ids,
                excluded_for_budget_ids=built_context.excluded_for_budget_ids,
                unhydrated_chunk_ids=unhydrated_chunk_ids,
                estimated_context_tokens=built_context.estimated_tokens,
                context_overflow=built_context.context_overflow,
                provider=provider.provider_name,
                model_name=provider.model_name,
                corpus_release_id=cleaned_release_id,
                retrieval_mode=retrieval_mode,
                rrf_k=self._settings.RRF_K if use_hybrid else None,
                max_relation_expansions=self._settings.MAX_RELATION_EXPANSIONS if use_hybrid else None,
                partial_failures=partial_failures,
                retrieval_trace=retrieval_trace,
            ),
            evidence=built_context.included_chunks,
        )
