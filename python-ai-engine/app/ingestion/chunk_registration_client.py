"""
app/ingestion/chunk_registration_client.py

Python-to-Java internal client for registering authoritative LegalChunks in
Java-owned PostgreSQL (`POST /api/internal/chunks/register`) before Qdrant
vector upsert.
"""

from __future__ import annotations

import logging
from typing import Any, Optional, Protocol, Sequence

import httpx
from pydantic import BaseModel, Field

from app.chunking.legal_chunker import LegalChunk
from app.config.settings import Settings
from app.utils.exceptions import DependencyUnavailableError, JuraServiceError

logger = logging.getLogger(__name__)

_MAX_JAVA_REGISTRATION_BATCH = 100


class ChunkRegistrationBatchResult(BaseModel):
    """Validated result of registering a batch of LegalChunks with Java."""

    corpus_release_id: str
    registered_chunk_ids: list[str] = Field(default_factory=list)
    already_existing_chunk_ids: list[str] = Field(default_factory=list)
    rejected_chunks: list[dict[str, Any]] = Field(default_factory=list)
    all_succeeded: bool = False


class ChunkRegistrationClient(Protocol):
    """Protocol for authoritative chunk registration with Java/PostgreSQL."""

    def register_chunks(
        self,
        corpus_release_id: str,
        chunks_with_point_ids: Sequence[tuple[LegalChunk, str]],
        batch_size: int = 32,
    ) -> ChunkRegistrationBatchResult:
        ...


class JavaChunkRegistrationClient:
    """
    HTTP client calling Java Spring Boot's internal chunk registration endpoint:
      POST {JAVA_BACKEND_URL}/api/internal/chunks/register
    """

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.JAVA_BACKEND_URL.rstrip("/")
        self._transport = transport

    def register_chunks(
        self,
        corpus_release_id: str,
        chunks_with_point_ids: Sequence[tuple[LegalChunk, str]],
        batch_size: int = 32,
    ) -> ChunkRegistrationBatchResult:
        items = list(chunks_with_point_ids)
        if not items:
            return ChunkRegistrationBatchResult(
                corpus_release_id=corpus_release_id,
                all_succeeded=True,
            )

        effective_batch = max(1, min(batch_size, _MAX_JAVA_REGISTRATION_BATCH))
        url = f"{self._base_url}/api/internal/chunks/register"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._settings.INTERNAL_API_TOKEN:
            headers["X-Internal-Token"] = self._settings.INTERNAL_API_TOKEN

        all_registered: list[str] = []
        all_existing: list[str] = []
        all_rejected: list[dict[str, Any]] = []

        client_kwargs: dict[str, Any] = {"timeout": self._settings.REQUEST_TIMEOUT_SECONDS}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        for start in range(0, len(items), effective_batch):
            batch = items[start : start + effective_batch]
            submitted_ids = [chunk.chunk_id for chunk, _ in batch]
            payload = {
                "corpusReleaseId": corpus_release_id,
                "chunks": [
                    {
                        "chunkId": chunk.chunk_id,
                        "qdrantPointId": point_id,
                        "instrumentId": chunk.instrument_id,
                        "provisionId": chunk.provision_id,
                        "provisionVersionId": chunk.provision_version_id,
                        "sourceDocumentId": chunk.source_document_id,
                        "unitType": chunk.unit_type,
                        "chapter": chunk.chapter,
                        "sectionOrRule": chunk.section_or_rule,
                        "heading": chunk.heading,
                        "subsections": list(chunk.subsections),
                        "pageStart": chunk.page_start,
                        "pageEnd": chunk.page_end,
                        "chunkIndex": chunk.chunk_index,
                        "totalChunksInUnit": chunk.total_chunks_in_unit,
                        "chunkText": chunk.text,
                        "parsedConfidently": chunk.parsed_confidently,
                    }
                    for chunk, point_id in batch
                ],
            }

            try:
                with httpx.Client(**client_kwargs) as client:
                    response = client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
            except httpx.TimeoutException as exc:
                raise DependencyUnavailableError(
                    message=f"Java chunk registration timed out after {self._settings.REQUEST_TIMEOUT_SECONDS}s",
                    details={"url": url},
                ) from exc
            except httpx.HTTPStatusError as exc:
                raise DependencyUnavailableError(
                    message=f"Java chunk registration returned HTTP {exc.response.status_code}",
                    details={"url": url, "status_code": exc.response.status_code},
                ) from exc
            except Exception as exc:
                raise DependencyUnavailableError(
                    message=f"Failed to connect to Java chunk registration endpoint: {exc}",
                    details={"url": url},
                ) from exc

            if not isinstance(data, dict):
                raise DependencyUnavailableError(
                    message="Java chunk registration returned non-object JSON response",
                    details={"url": url},
                )

            returned_release = str(data.get("corpusReleaseId", ""))
            if returned_release != corpus_release_id:
                raise JuraServiceError(
                    message=(
                        f"Java registration returned mismatched corpusReleaseId "
                        f"({returned_release!r} != {corpus_release_id!r})"
                    ),
                    status_code=502,
                    error_code="REGISTRATION_RELEASE_MISMATCH",
                )

            raw_reg = data.get("registeredChunkIds")
            raw_exist = data.get("alreadyExistingChunkIds")
            raw_rej = data.get("rejectedChunks")
            raw_ok = data.get("allSucceeded")

            if (
                not isinstance(raw_reg, list)
                or not isinstance(raw_exist, list)
                or not isinstance(raw_rej, list)
                or not isinstance(raw_ok, bool)
            ):
                raise JuraServiceError(
                    message="Java chunk registration returned malformed response structure",
                    status_code=502,
                    error_code="REGISTRATION_MALFORMED_RESPONSE",
                )

            reg_ids = [str(cid) for cid in raw_reg]
            exist_ids = [str(cid) for cid in raw_exist]
            rej_items = list(raw_rej)
            batch_ok = raw_ok

            submitted_set = set(submitted_ids)
            reg_set = set(reg_ids)
            exist_set = set(exist_ids)

            dup_in_reg = len(reg_ids) != len(reg_set)
            dup_in_exist = len(exist_ids) != len(exist_set)
            overlap_ids = sorted(reg_set & exist_set)
            unexpected_ids = sorted((reg_set | exist_set) - submitted_set)
            missing_from_response = [cid for cid in submitted_ids if cid not in (reg_set | exist_set)]

            if (
                dup_in_reg
                or dup_in_exist
                or overlap_ids
                or unexpected_ids
                or missing_from_response
                or rej_items
                or not batch_ok
            ):
                raise JuraServiceError(
                    message=(
                        "Java chunk registration response accounting invalid: "
                        f"missing={missing_from_response}, unexpected={unexpected_ids}, "
                        f"overlap={overlap_ids}, dup_reg={dup_in_reg}, dup_exist={dup_in_exist}, "
                        f"rejected={len(rej_items)}"
                    ),
                    status_code=502,
                    error_code="REGISTRATION_INCOMPLETE",
                    details={
                        "missing_chunk_ids": missing_from_response,
                        "unexpected_chunk_ids": unexpected_ids,
                        "overlapping_chunk_ids": overlap_ids,
                        "duplicate_in_registered": dup_in_reg,
                        "duplicate_in_existing": dup_in_exist,
                        "rejected_chunks": rej_items,
                    },
                )

            all_registered.extend(reg_ids)
            all_existing.extend(exist_ids)
            all_rejected.extend(rej_items)

        return ChunkRegistrationBatchResult(
            corpus_release_id=corpus_release_id,
            registered_chunk_ids=all_registered,
            already_existing_chunk_ids=all_existing,
            rejected_chunks=all_rejected,
            all_succeeded=True,
        )
