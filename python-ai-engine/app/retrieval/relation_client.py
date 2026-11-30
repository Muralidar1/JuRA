"""
app/retrieval/relation_client.py

Phase 8: Client for Java's controlled 1-hop reviewed relation expansion endpoint:
  POST {JAVA_BACKEND_URL}/api/internal/chunks/relations/expand
"""

from __future__ import annotations

from typing import Optional, Protocol, Sequence

import httpx
from pydantic import BaseModel, Field

from app.config.settings import Settings
from app.utils.exceptions import DependencyUnavailableError


class InspectedRelation(BaseModel):
    relation_id: str
    relation_type: str
    source_provision_id: str
    target_provision_id: str
    source_version_id: Optional[str] = None
    target_version_id: Optional[str] = None
    verification_status: str
    included: bool = False
    exclusion_reason: Optional[str] = None


class LinkedChunkRecord(BaseModel):
    chunk_id: str
    point_id: Optional[str] = None
    instrument_id: Optional[str] = None
    provision_id: Optional[str] = None
    provision_version_id: Optional[str] = None
    document_id: Optional[str] = None
    corpus_release_id: Optional[str] = None
    section_number: Optional[str] = None
    heading: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    relation_id: str
    relation_type: str
    source_provision_id: str
    target_provision_id: str
    expansion_depth: int = 1
    reason: str


class RelationExpandResult(BaseModel):
    corpus_release_id: str
    inspected_relations: list[InspectedRelation] = Field(default_factory=list)
    linked_chunks: list[LinkedChunkRecord] = Field(default_factory=list)


class RelationExpansionClient(Protocol):
    def expand_relations(
        self,
        corpus_release_id: str,
        eligible_provision_version_ids: Sequence[str],
        source_provision_ids: Sequence[str],
        max_expansions: int = 5,
    ) -> RelationExpandResult:
        ...


class InMemoryRelationExpansionClient:
    """In-memory relation expansion client for unit tests and evaluation."""

    def __init__(
        self,
        inspected: Optional[list[InspectedRelation]] = None,
        linked: Optional[list[LinkedChunkRecord]] = None,
    ) -> None:
        self._inspected = list(inspected or [])
        self._linked = list(linked or [])

    def expand_relations(
        self,
        corpus_release_id: str,
        eligible_provision_version_ids: Sequence[str],
        source_provision_ids: Sequence[str],
        max_expansions: int = 5,
    ) -> RelationExpandResult:
        eligible = {str(v).strip() for v in eligible_provision_version_ids if str(v).strip()}
        sources = {str(s).strip() for s in source_provision_ids if str(s).strip()}
        if not eligible or not sources or max_expansions <= 0:
            return RelationExpandResult(corpus_release_id=corpus_release_id)

        filtered_linked = [
            c for c in self._linked
            if c.source_provision_id in sources and c.provision_version_id in eligible
        ][:max_expansions]
        return RelationExpandResult(
            corpus_release_id=corpus_release_id,
            inspected_relations=list(self._inspected),
            linked_chunks=filtered_linked,
        )


class JavaRelationExpansionClient:
    """HTTP client calling Java Spring Boot's controlled relation expansion endpoint."""

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.JAVA_BACKEND_URL.rstrip("/")
        self._transport = transport

    def expand_relations(
        self,
        corpus_release_id: str,
        eligible_provision_version_ids: Sequence[str],
        source_provision_ids: Sequence[str],
        max_expansions: int = 5,
    ) -> RelationExpandResult:
        eligible_list = [str(v).strip() for v in eligible_provision_version_ids if str(v).strip()]
        source_list = [str(s).strip() for s in source_provision_ids if str(s).strip()]
        if not eligible_list or not source_list or max_expansions <= 0:
            return RelationExpandResult(corpus_release_id=corpus_release_id)

        url = f"{self._base_url}/api/internal/chunks/relations/expand"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._settings.INTERNAL_API_TOKEN:
            headers["X-Internal-Token"] = self._settings.INTERNAL_API_TOKEN

        payload = {
            "corpus_release_id": corpus_release_id,
            "eligible_provision_version_ids": eligible_list,
            "source_provision_ids": source_list,
            "max_expansions": max_expansions,
        }
        try:
            with httpx.Client(
                timeout=self._settings.REQUEST_TIMEOUT_SECONDS,
                transport=self._transport,
            ) as client:
                resp = client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                f"Relation expansion via Java failed: {exc}",
                details={"url": url, "corpus_release_id": corpus_release_id},
            ) from exc

        if resp.status_code != 200:
            raise DependencyUnavailableError(
                f"Java relation expansion returned HTTP {resp.status_code}",
                details={"url": url, "status_code": resp.status_code, "body": resp.text[:300]},
            )

        data = resp.json()
        return RelationExpandResult(
            corpus_release_id=str(data.get("corpus_release_id", corpus_release_id)),
            inspected_relations=[InspectedRelation(**r) for r in data.get("inspected_relations", [])],
            linked_chunks=[LinkedChunkRecord(**c) for c in data.get("linked_chunks", [])],
        )
