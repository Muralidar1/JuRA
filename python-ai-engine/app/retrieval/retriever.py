"""
app/retrieval/retriever.py

Phase 5 semantic retrieval:
  Query & mandatory corpus_release_id validation
  -> Query embedding (EmbeddingService)
  -> Release-scoped Qdrant vector search
  -> Relevance score filtering & deduplication
  -> Authoritative chunk-text & provenance hydration via Java/PostgreSQL
     (unhydrated or provenance-mismatched chunks are excluded, never passed to LLM)
"""

from __future__ import annotations

from typing import Any, Optional, Protocol, Sequence

import httpx
from pydantic import BaseModel, Field

from app.config.settings import Settings
from app.embeddings.embedding_service import EmbeddingService
from app.models.rag_contracts import RetrievedChunkEvidence
from app.utils.exceptions import DependencyUnavailableError, JuraServiceError
from app.vectorstore.qdrant_service import QdrantVectorStoreService


class HydratedChunkRecord(BaseModel):
    """Authoritative chunk text and provenance returned by Java/PostgreSQL."""

    chunk_id: str
    instrument_id: Optional[str] = None
    provision_id: Optional[str] = None
    provision_version_id: Optional[str] = None
    document_id: Optional[str] = None
    corpus_release_id: Optional[str] = None
    section_number: Optional[str] = None
    heading: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    chunk_text: str


class HydrationResult(BaseModel):
    """Result of hydrating retrieved chunk IDs within a single corpus release."""

    corpus_release_id: str
    records_by_chunk_id: dict[str, HydratedChunkRecord] = Field(default_factory=dict)
    missing_chunk_ids: list[str] = Field(default_factory=list)


class ChunkTextResolver(Protocol):
    """Abstraction for hydrating authoritative chunk text by chunk_id and corpus_release_id."""

    def resolve_chunks(
        self, chunk_ids: Sequence[str], corpus_release_id: str
    ) -> HydrationResult:
        ...


class InMemoryChunkTextResolver:
    """In-memory chunk text resolver for unit tests and local fixtures."""

    def __init__(
        self,
        records_by_chunk_id: Optional[dict[str, str | HydratedChunkRecord]] = None,
    ) -> None:
        self._records = dict(records_by_chunk_id or {})

    def resolve_chunks(
        self, chunk_ids: Sequence[str], corpus_release_id: str
    ) -> HydrationResult:
        records: dict[str, HydratedChunkRecord] = {}
        missing: list[str] = []
        for cid in chunk_ids:
            entry = self._records.get(cid)
            if isinstance(entry, HydratedChunkRecord):
                if entry.chunk_text and entry.chunk_text.strip():
                    records[cid] = entry
                else:
                    missing.append(cid)
            elif isinstance(entry, str) and entry.strip():
                records[cid] = HydratedChunkRecord(
                    chunk_id=cid,
                    corpus_release_id=corpus_release_id,
                    chunk_text=entry,
                )
            else:
                missing.append(cid)
        return HydrationResult(
            corpus_release_id=corpus_release_id,
            records_by_chunk_id=records,
            missing_chunk_ids=missing,
        )


class JavaChunkHydrationResolver:
    """
    HTTP client calling Java Spring Boot's authoritative chunk hydration endpoint:
      POST {JAVA_BACKEND_URL}/api/internal/chunks/hydrate
    """

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.JAVA_BACKEND_URL.rstrip("/")
        self._transport = transport

    def resolve_chunks(
        self, chunk_ids: Sequence[str], corpus_release_id: str
    ) -> HydrationResult:
        id_list = [cid for cid in chunk_ids if cid]
        if not id_list:
            return HydrationResult(corpus_release_id=corpus_release_id)

        url = f"{self._base_url}/api/internal/chunks/hydrate"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._settings.INTERNAL_API_TOKEN:
            headers["X-Internal-Token"] = self._settings.INTERNAL_API_TOKEN

        payload = {
            "corpusReleaseId": corpus_release_id,
            "chunkIds": id_list,
        }
        client_kwargs: dict[str, Any] = {"timeout": self._settings.REQUEST_TIMEOUT_SECONDS}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        try:
            with httpx.Client(**client_kwargs) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise DependencyUnavailableError(
                message=f"Java chunk hydration timed out after {self._settings.REQUEST_TIMEOUT_SECONDS}s",
                details={"url": url},
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise DependencyUnavailableError(
                message=f"Java chunk hydration returned HTTP {exc.response.status_code}",
                details={"url": url, "status_code": exc.response.status_code},
            ) from exc
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to connect to Java chunk hydration endpoint: {exc}",
                details={"url": url},
            ) from exc

        if not isinstance(data, dict):
            raise DependencyUnavailableError(
                message="Java chunk hydration returned non-object JSON response",
                details={"url": url},
            )

        returned_release = str(data.get("corpusReleaseId", ""))
        if returned_release != corpus_release_id:
            raise JuraServiceError(
                message=(
                    f"Java hydration returned mismatched corpusReleaseId "
                    f"({returned_release!r} != {corpus_release_id!r})"
                ),
                status_code=502,
                error_code="HYDRATION_PROVENANCE_MISMATCH",
            )

        records: dict[str, HydratedChunkRecord] = {}
        for item in data.get("chunks", []):
            cid = str(item.get("chunkId", ""))
            text = item.get("chunkText")
            if not cid or not isinstance(text, str) or not text.strip():
                continue
            records[cid] = HydratedChunkRecord(
                chunk_id=cid,
                instrument_id=str(item["instrumentId"]) if item.get("instrumentId") else None,
                provision_id=str(item["provisionId"]) if item.get("provisionId") else None,
                provision_version_id=(
                    str(item["provisionVersionId"]) if item.get("provisionVersionId") else None
                ),
                document_id=str(item["sourceDocumentId"]) if item.get("sourceDocumentId") else None,
                corpus_release_id=str(item["corpusReleaseId"]) if item.get("corpusReleaseId") else None,
                section_number=item.get("sectionOrRule"),
                heading=item.get("heading"),
                page_start=item.get("pageStart"),
                page_end=item.get("pageEnd"),
                chunk_text=text,
            )

        missing = [str(m) for m in data.get("missingChunkIds", [])]
        for cid in id_list:
            if cid not in records and cid not in missing:
                missing.append(cid)

        return HydrationResult(
            corpus_release_id=corpus_release_id,
            records_by_chunk_id=records,
            missing_chunk_ids=missing,
        )


class SemanticRetriever:
    """Retrieves top-K semantically relevant chunks from Qdrant scoped to corpus_release_id."""

    def __init__(
        self,
        settings: Settings,
        embedding_service: EmbeddingService,
        qdrant_service: QdrantVectorStoreService,
        text_resolver: Optional[ChunkTextResolver] = None,
    ) -> None:
        self._settings = settings
        self._embedding_service = embedding_service
        self._qdrant_service = qdrant_service
        self._text_resolver = text_resolver

    def validate_query(self, query: str) -> str:
        """Validate non-empty query and enforce MAX_QUERY_LENGTH."""
        if not isinstance(query, str):
            raise JuraServiceError(
                message="Query must be a string",
                status_code=400,
                error_code="INVALID_QUERY",
            )
        cleaned = query.strip()
        if not cleaned:
            raise JuraServiceError(
                message="Query must not be empty or whitespace-only",
                status_code=400,
                error_code="INVALID_QUERY",
            )
        if len(cleaned) > self._settings.MAX_QUERY_LENGTH:
            raise JuraServiceError(
                message=(
                    f"Query length ({len(cleaned)}) exceeds maximum allowed "
                    f"MAX_QUERY_LENGTH ({self._settings.MAX_QUERY_LENGTH})"
                ),
                status_code=400,
                error_code="QUERY_TOO_LONG",
                details={"max_length": self._settings.MAX_QUERY_LENGTH, "actual_length": len(cleaned)},
            )
        return cleaned

    @staticmethod
    def validate_corpus_release_id(corpus_release_id: str) -> str:
        """Enforce mandatory non-empty corpus_release_id at the service layer."""
        if not isinstance(corpus_release_id, str) or not corpus_release_id.strip():
            raise JuraServiceError(
                message="corpus_release_id is mandatory and must not be empty",
                status_code=400,
                error_code="INVALID_CORPUS_RELEASE_ID",
            )
        return corpus_release_id.strip()

    @staticmethod
    def _normalize_optional_str(value: Any) -> Optional[str]:
        if value is None:
            return None
        s = str(value).strip()
        return s if s else None

    @staticmethod
    def _normalize_positive_int(value: Any) -> Optional[int]:
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            return None
        return value

    @classmethod
    def _provenance_matches(
        cls,
        expected_chunk_id: str,
        qdrant_payload: dict[str, Any],
        hydrated: HydratedChunkRecord,
        expected_release_id: str,
    ) -> bool:
        """
        Strictly verify all required provenance fields (non-null on BOTH Qdrant
        and Java hydration, and equal) plus nullable section_number consistency.
        """
        # 1. Required string identifiers
        required_pairs = (
            (cls._normalize_optional_str(qdrant_payload.get("chunk_id")), cls._normalize_optional_str(hydrated.chunk_id)),
            (cls._normalize_optional_str(qdrant_payload.get("corpus_release_id")), cls._normalize_optional_str(hydrated.corpus_release_id)),
            (cls._normalize_optional_str(qdrant_payload.get("document_id")), cls._normalize_optional_str(hydrated.document_id)),
            (cls._normalize_optional_str(qdrant_payload.get("instrument_id")), cls._normalize_optional_str(hydrated.instrument_id)),
            (cls._normalize_optional_str(qdrant_payload.get("provision_id")), cls._normalize_optional_str(hydrated.provision_id)),
            (cls._normalize_optional_str(qdrant_payload.get("provision_version_id")), cls._normalize_optional_str(hydrated.provision_version_id)),
        )
        for q_val, h_val in required_pairs:
            if q_val is None or h_val is None or q_val != h_val:
                return False

        if hydrated.chunk_id != expected_chunk_id or hydrated.corpus_release_id != expected_release_id:
            return False

        # 2. Required page_start / page_end (positive integers, matching on both sides)
        q_start = cls._normalize_positive_int(qdrant_payload.get("page_start"))
        h_start = cls._normalize_positive_int(hydrated.page_start)
        q_end = cls._normalize_positive_int(qdrant_payload.get("page_end"))
        h_end = cls._normalize_positive_int(hydrated.page_end)
        if q_start is None or h_start is None or q_end is None or h_end is None:
            return False
        if q_start != h_start or q_end != h_end or h_end < h_start:
            return False

        # 3. Legitimately nullable section_number / sectionOrRule (must match if present on either side)
        q_sec = cls._normalize_optional_str(qdrant_payload.get("section_number"))
        h_sec = cls._normalize_optional_str(hydrated.section_number)
        if q_sec != h_sec:
            return False

        return True

    def retrieve(
        self,
        query: str,
        corpus_release_id: str,
        top_k: Optional[int] = None,
        min_score: Optional[float] = None,
        filters: Optional[dict[str, Any]] = None,
        collection_name: Optional[str] = None,
        eligible_provision_version_ids: Optional[Sequence[str]] = None,
    ) -> tuple[list[RetrievedChunkEvidence], list[str], int]:
        """
        Embed query, search Qdrant (always filtered by corpus_release_id and, when
        supplied by Java, eligible_provision_version_ids), filter by min_score,
        deduplicate by chunk_id, and hydrate chunk text.

        Returns (hydrated_evidence, unhydrated_chunk_ids, raw_qdrant_hit_count).
        Unhydrated or provenance-mismatched chunks are NEVER included in `hydrated_evidence`.
        """
        cleaned_query = self.validate_query(query)
        cleaned_release_id = self.validate_corpus_release_id(corpus_release_id)
        effective_k = top_k if top_k is not None else self._settings.RAG_TOP_K
        effective_min_score = min_score if min_score is not None else self._settings.RAG_MIN_SCORE

        eligible_set: Optional[set[str]] = None
        merged_filters: dict[str, Any] = dict(filters or {})
        merged_filters["corpus_release_id"] = cleaned_release_id

        if eligible_provision_version_ids is not None:
            eligible_list = [str(v).strip() for v in eligible_provision_version_ids if str(v).strip()]
            if not eligible_list:
                # Java explicitly determined zero eligible provision versions -> abstain without searching
                return [], [], 0
            eligible_set = set(eligible_list)
            merged_filters["provision_version_id"] = sorted(eligible_set)

        query_vector = self._embedding_service.embed_text(cleaned_query)
        raw_hits = self._qdrant_service.search(
            query_vector=query_vector,
            limit=effective_k,
            filters=merged_filters,
            collection_name=collection_name,
        )

        # Relevance filtering + deduplication by chunk_id
        seen_cids: set[str] = set()
        filtered_hits = []
        for hit in raw_hits:
            if hit.score < effective_min_score:
                continue
            cid = str(hit.payload.get("chunk_id") or hit.point_id)
            if cid in seen_cids:
                continue
            seen_cids.add(cid)
            filtered_hits.append((cid, hit))

        if not filtered_hits:
            return [], [], len(raw_hits)

        chunk_ids = [cid for cid, _ in filtered_hits]
        if self._text_resolver is None:
            return [], chunk_ids, len(raw_hits)

        hydration = self._text_resolver.resolve_chunks(chunk_ids, cleaned_release_id)

        evidence: list[RetrievedChunkEvidence] = []
        unhydrated_ids: list[str] = []

        for cid, hit in filtered_hits:
            pl = hit.payload
            record = hydration.records_by_chunk_id.get(cid)
            if record is None or not record.chunk_text.strip():
                unhydrated_ids.append(cid)
                continue
            if not self._provenance_matches(cid, pl, record, cleaned_release_id):
                unhydrated_ids.append(cid)
                continue
            if eligible_set is not None and record.provision_version_id not in eligible_set:
                unhydrated_ids.append(cid)
                continue

            evidence.append(
                RetrievedChunkEvidence(
                    chunk_id=cid,
                    point_id=hit.point_id,
                    score=hit.score,
                    instrument_id=record.instrument_id or pl.get("instrument_id"),
                    provision_id=record.provision_id or pl.get("provision_id"),
                    provision_version_id=record.provision_version_id or pl.get("provision_version_id"),
                    document_id=record.document_id or pl.get("document_id"),
                    corpus_release_id=cleaned_release_id,
                    section_number=record.section_number or pl.get("section_number"),
                    heading=record.heading or pl.get("heading"),
                    page_start=record.page_start or pl.get("page_start") or pl.get("page_number"),
                    page_end=record.page_end or pl.get("page_end") or pl.get("page_number"),
                    legal_status=pl.get("legal_status"),
                    text=record.chunk_text,
                    text_resolved=True,
                )
            )

        return evidence, unhydrated_ids, len(raw_hits)
