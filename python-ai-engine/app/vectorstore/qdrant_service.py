"""
app/vectorstore/qdrant_service.py

Qdrant vector store integration for JuRA Phase 4.
Handles client initialization, health checks, collection creation/validation,
deterministic point IDs, provenance payload construction, upserts, point
retrieval, and basic similarity search with payload filtering.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional, Sequence

from pydantic import BaseModel, Field
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointIdsList,
    PointStruct,
    VectorParams,
)

from app.chunking.legal_chunker import LegalChunk
from app.config.settings import Settings
from app.embeddings.embedding_service import EmbeddingModelInfo
from app.utils.exceptions import ConfigurationError, DependencyUnavailableError, JuraServiceError

logger = logging.getLogger(__name__)

_DISTANCE_MAP: dict[str, Distance] = {
    "Cosine": Distance.COSINE,
    "Dot": Distance.DOT,
    "Euclid": Distance.EUCLID,
}

_JURA_POINT_UUID_NAMESPACE = uuid.UUID("8f6d7b9c-4e1a-4b7f-9f35-3e6b2d4a1c08")


class CollectionValidationResult(BaseModel):
    """Result of validating an existing Qdrant collection's vector configuration."""

    collection_name: str
    exists: bool
    valid: bool
    actual_dimension: Optional[int] = None
    expected_dimension: int
    actual_distance: Optional[str] = None
    expected_distance: str


class VectorSearchResult(BaseModel):
    """Single similarity search hit returned from Qdrant."""

    point_id: str
    score: float
    payload: dict[str, Any] = Field(default_factory=dict)


def compute_qdrant_point_id(chunk_id: str) -> str:
    """
    Generate a deterministic UUIDv5 Qdrant point ID from a stable Phase 3 chunk_id.
    Repeated ingestion of the same chunk_id produces the identical point UUID,
    ensuring idempotent upsert behavior without duplicate points.
    """
    if not isinstance(chunk_id, str) or not chunk_id.strip():
        raise ValueError("chunk_id must be a non-empty string")
    return str(uuid.uuid5(_JURA_POINT_UUID_NAMESPACE, f"jura:chunk:{chunk_id.strip()}"))


def build_chunk_payload(
    chunk: LegalChunk,
    embedding_info: Optional[EmbeddingModelInfo] = None,
) -> dict[str, Any]:
    """
    Construct a compact Qdrant payload containing provenance and filtering
    metadata only. Authoritative legal text remains in PostgreSQL / source
    documents and is not duplicated here.
    """
    payload: dict[str, Any] = {
        "chunk_id": chunk.chunk_id,
        "instrument_id": chunk.instrument_id,
        "provision_id": chunk.provision_id,
        "provision_version_id": chunk.provision_version_id,
        "document_id": chunk.source_document_id,
        "section_number": chunk.section_or_rule,
        "unit_type": chunk.unit_type,
        "chapter": chunk.chapter,
        "heading": chunk.heading,
        "subsections": list(chunk.subsections),
        "page_number": chunk.page_start,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "legal_status": chunk.legal_status,
        "corpus_release_id": chunk.corpus_release_id,
        "corpus_release_tag": chunk.corpus_release_tag,
        "valid_from": chunk.valid_from.isoformat() if chunk.valid_from else None,
        "valid_to": chunk.valid_to.isoformat() if chunk.valid_to else None,
        "parsed_confidently": chunk.parsed_confidently,
        "chunk_index": chunk.chunk_index,
        "total_chunks_in_unit": chunk.total_chunks_in_unit,
    }
    if embedding_info is not None:
        payload["embedding_model"] = embedding_info.model_name
        payload["embedding_model_revision"] = embedding_info.revision
        payload["embedding_dimension"] = embedding_info.dimension
    return payload


def build_qdrant_filter(filters: Optional[dict[str, Any]]) -> Optional[Filter]:
    """Build a Qdrant Filter with exact MatchValue or MatchAny conditions from a dict."""
    if not filters:
        return None
    conditions: list[FieldCondition] = []
    for key, value in filters.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple, set)):
            items = [v for v in value if v is not None]
            if not items:
                continue
            conditions.append(FieldCondition(key=key, match=MatchAny(any=items)))
        else:
            conditions.append(FieldCondition(key=key, match=MatchValue(value=value)))
    return Filter(must=conditions) if conditions else None


class QdrantVectorStoreService:
    """Service wrapping QdrantClient with explicit validation and error handling."""

    def __init__(
        self,
        settings: Settings,
        client: Optional[QdrantClient] = None,
    ) -> None:
        self._settings = settings
        self._client = client

    def _get_client(self) -> QdrantClient:
        if self._client is not None:
            return self._client

        try:
            if self._settings.QDRANT_URL:
                self._client = QdrantClient(
                    url=self._settings.QDRANT_URL,
                    api_key=self._settings.QDRANT_API_KEY,
                    timeout=self._settings.REQUEST_TIMEOUT_SECONDS,
                )
            else:
                self._client = QdrantClient(
                    host=self._settings.QDRANT_HOST,
                    port=self._settings.QDRANT_PORT,
                    api_key=self._settings.QDRANT_API_KEY,
                    timeout=self._settings.REQUEST_TIMEOUT_SECONDS,
                )
            return self._client
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to initialize Qdrant client: {exc}",
                details={"qdrant_url": self._settings.qdrant_base_url()},
            ) from exc

    def _distance_enum(self) -> Distance:
        metric = self._settings.QDRANT_DISTANCE_METRIC
        if metric not in _DISTANCE_MAP:
            raise ConfigurationError(f"Unsupported QDRANT_DISTANCE_METRIC: {metric}")
        return _DISTANCE_MAP[metric]

    def health_check(self) -> bool:
        """Check whether Qdrant responds to a lightweight collection listing call."""
        try:
            self._get_client().get_collections()
            return True
        except Exception as exc:
            logger.warning("Qdrant health check failed: %s", exc)
            return False

    def collection_exists(self, collection_name: Optional[str] = None) -> bool:
        """Return whether the target collection exists in Qdrant."""
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        try:
            return bool(self._get_client().collection_exists(collection_name=target))
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Qdrant collection existence check failed for '{target}': {exc}",
                details={"collection_name": target},
            ) from exc

    def validate_collection_config(
        self, collection_name: Optional[str] = None
    ) -> CollectionValidationResult:
        """
        Validate that an existing collection matches configured vector dimensions
        and distance metric. Raises ConfigurationError on mismatch.
        """
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        expected_dim = self._settings.EMBEDDING_DIMENSION
        expected_distance = self._distance_enum().value

        if not self.collection_exists(target):
            return CollectionValidationResult(
                collection_name=target,
                exists=False,
                valid=False,
                expected_dimension=expected_dim,
                expected_distance=expected_distance,
            )

        try:
            info = self._get_client().get_collection(collection_name=target)
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to inspect Qdrant collection '{target}': {exc}",
                details={"collection_name": target},
            ) from exc

        vectors_cfg = getattr(getattr(info, "config", None), "params", None)
        vectors_cfg = getattr(vectors_cfg, "vectors", None)

        if isinstance(vectors_cfg, dict):
            # Named vectors are not used in Phase 4 default single-vector schema
            raise ConfigurationError(
                f"Qdrant collection '{target}' uses named vectors, expected single unnamed vector config",
                details={"collection_name": target},
            )

        actual_dim = getattr(vectors_cfg, "size", None)
        actual_dist_obj = getattr(vectors_cfg, "distance", None)
        actual_distance = (
            actual_dist_obj.value
            if hasattr(actual_dist_obj, "value")
            else str(actual_dist_obj)
            if actual_dist_obj is not None
            else None
        )

        valid = (actual_dim == expected_dim) and (
            actual_distance is not None
            and actual_distance.lower() == expected_distance.lower()
        )

        if not valid:
            raise ConfigurationError(
                f"Qdrant collection '{target}' configuration mismatch: "
                f"expected (size={expected_dim}, distance={expected_distance}), "
                f"found (size={actual_dim}, distance={actual_distance}). "
                "Refusing to overwrite incompatible collection.",
                details={
                    "collection_name": target,
                    "expected_dimension": expected_dim,
                    "actual_dimension": actual_dim,
                    "expected_distance": expected_distance,
                    "actual_distance": actual_distance,
                },
            )

        return CollectionValidationResult(
            collection_name=target,
            exists=True,
            valid=True,
            actual_dimension=actual_dim,
            expected_dimension=expected_dim,
            actual_distance=actual_distance,
            expected_distance=expected_distance,
        )

    def ensure_collection(self, collection_name: Optional[str] = None) -> CollectionValidationResult:
        """
        Validate an existing collection or create it if it does not exist.
        Never overwrites an incompatible existing collection.
        """
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        if self.collection_exists(target):
            return self.validate_collection_config(target)

        expected_dim = self._settings.EMBEDDING_DIMENSION
        distance_enum = self._distance_enum()
        try:
            self._get_client().create_collection(
                collection_name=target,
                vectors_config=VectorParams(size=expected_dim, distance=distance_enum),
            )
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to create Qdrant collection '{target}': {exc}",
                details={"collection_name": target},
            ) from exc

        return self.validate_collection_config(target)

    def upsert_points(
        self,
        points: Sequence[PointStruct],
        collection_name: Optional[str] = None,
    ) -> int:
        """Upsert vector points into Qdrant and return the number of points sent."""
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        point_list = list(points)
        if not point_list:
            return 0

        try:
            self._get_client().upsert(
                collection_name=target,
                points=point_list,
                wait=True,
            )
            return len(point_list)
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to upsert {len(point_list)} point(s) to '{target}': {exc}",
                details={"collection_name": target, "points_count": len(point_list)},
            ) from exc

    def count_points(
        self,
        collection_name: Optional[str] = None,
        filters: Optional[dict[str, Any]] = None,
    ) -> int:
        """Return exact point count in the target collection, optionally scoped by filters."""
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        qdrant_filter = build_qdrant_filter(filters)
        try:
            result = self._get_client().count(
                collection_name=target,
                count_filter=qdrant_filter,
                exact=True,
            )
            return int(getattr(result, "count", 0))
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to count points in '{target}': {exc}",
                details={"collection_name": target},
            ) from exc

    def list_point_ids_by_filter(
        self,
        filters: dict[str, Any],
        collection_name: Optional[str] = None,
        page_size: int = 256,
    ) -> list[str]:
        """List all point IDs matching an explicit metadata filter."""
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        qdrant_filter = build_qdrant_filter(filters)
        if qdrant_filter is None:
            raise ValueError("list_point_ids_by_filter requires non-empty filters")

        ids: list[str] = []
        offset: Any = None
        try:
            while True:
                records, next_offset = self._get_client().scroll(
                    collection_name=target,
                    scroll_filter=qdrant_filter,
                    limit=page_size,
                    offset=offset,
                    with_payload=False,
                    with_vectors=False,
                )
                for rec in records:
                    ids.append(str(rec.id))
                if next_offset is None:
                    break
                offset = next_offset
            return ids
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to scroll point IDs in '{target}': {exc}",
                details={"collection_name": target},
            ) from exc

    def delete_points_by_ids(
        self,
        point_ids: Sequence[str],
        collection_name: Optional[str] = None,
    ) -> int:
        """Delete specific points by ID and return the number of IDs targeted."""
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        id_list = [str(pid) for pid in point_ids]
        if not id_list:
            return 0
        try:
            self._get_client().delete(
                collection_name=target,
                points_selector=PointIdsList(points=id_list),
                wait=True,
            )
            return len(id_list)
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to delete {len(id_list)} point(s) from '{target}': {exc}",
                details={"collection_name": target, "ids_count": len(id_list)},
            ) from exc

    def get_points_by_ids(
        self,
        point_ids: Sequence[str],
        collection_name: Optional[str] = None,
        with_payload: bool = True,
        with_vectors: bool = False,
    ) -> list[dict[str, Any]]:
        """Retrieve points by their deterministic Qdrant IDs."""
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        id_list = list(point_ids)
        if not id_list:
            return []

        try:
            records = self._get_client().retrieve(
                collection_name=target,
                ids=id_list,
                with_payload=with_payload,
                with_vectors=with_vectors,
            )
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Failed to retrieve points from '{target}': {exc}",
                details={"collection_name": target, "ids_count": len(id_list)},
            ) from exc

        results: list[dict[str, Any]] = []
        for rec in records:
            results.append(
                {
                    "id": str(rec.id),
                    "payload": dict(rec.payload or {}) if with_payload else {},
                    "vector": rec.vector if with_vectors else None,
                }
            )
        return results

    def search(
        self,
        query_vector: Sequence[float],
        limit: int = 5,
        filters: Optional[dict[str, Any]] = None,
        collection_name: Optional[str] = None,
    ) -> list[VectorSearchResult]:
        """
        Run basic vector similarity search with optional exact-match payload filtering.

        Note for Phase 5+ retrieval: multiple corpus releases coexist in the same
        collection; callers MUST include `corpus_release_id` in `filters` to prevent
        cross-release or superseded-release leakage.
        """
        target = collection_name or self._settings.QDRANT_COLLECTION_NAME
        vec = [float(v) for v in query_vector]
        if len(vec) != self._settings.EMBEDDING_DIMENSION:
            raise JuraServiceError(
                message=(
                    f"Query vector dimension mismatch: expected {self._settings.EMBEDDING_DIMENSION}, "
                    f"got {len(vec)}"
                ),
                status_code=400,
                error_code="QUERY_VECTOR_DIMENSION_MISMATCH",
            )

        qdrant_filter = build_qdrant_filter(filters)
        try:
            response = self._get_client().query_points(
                collection_name=target,
                query=vec,
                query_filter=qdrant_filter,
                limit=limit,
                with_payload=True,
            )
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Vector search failed on '{target}': {exc}",
                details={"collection_name": target},
            ) from exc

        hits = getattr(response, "points", response)
        return [
            VectorSearchResult(
                point_id=str(hit.id),
                score=float(hit.score),
                payload=dict(hit.payload or {}),
            )
            for hit in hits
        ]
