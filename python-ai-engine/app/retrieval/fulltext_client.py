"""
app/retrieval/fulltext_client.py

Phase 8: Client for Java's PostgreSQL full-text search endpoint:
  POST {JAVA_BACKEND_URL}/api/internal/chunks/search
"""

from __future__ import annotations

from typing import Optional, Protocol, Sequence

import httpx
from pydantic import BaseModel, Field

from app.config.settings import Settings
from app.utils.exceptions import DependencyUnavailableError


class FullTextHit(BaseModel):
    chunk_id: str
    instrument_id: Optional[str] = None
    provision_id: Optional[str] = None
    provision_version_id: Optional[str] = None
    document_id: Optional[str] = None
    section_number: Optional[str] = None
    unit_type: Optional[str] = None
    heading: Optional[str] = None
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    rank: Optional[int] = None
    score: Optional[float] = None
    exact_identifier_match: bool = False
    matched_identifier: Optional[str] = None


class FullTextSearchResult(BaseModel):
    corpus_release_id: str
    search_config: str = "english"
    total_hits: int = 0
    results: list[FullTextHit] = Field(default_factory=list)
    exact_identifier_matches: list[FullTextHit] = Field(default_factory=list)


class FullTextSearchClient(Protocol):
    def search_chunks(
        self,
        query: str,
        corpus_release_id: str,
        eligible_provision_version_ids: Sequence[str],
        limit: int = 10,
    ) -> FullTextSearchResult:
        ...


class InMemoryFullTextSearchClient:
    """In-memory FTS client for deterministic unit tests and evaluation."""

    def __init__(self, hits_by_query: Optional[dict[str, list[FullTextHit]]] = None) -> None:
        self._hits_by_query = dict(hits_by_query or {})

    def search_chunks(
        self,
        query: str,
        corpus_release_id: str,
        eligible_provision_version_ids: Sequence[str],
        limit: int = 10,
    ) -> FullTextSearchResult:
        eligible = {str(v).strip() for v in eligible_provision_version_ids if str(v).strip()}
        if not eligible:
            return FullTextSearchResult(corpus_release_id=corpus_release_id)
        raw_hits = self._hits_by_query.get(query, [])
        filtered = [
            h for h in raw_hits if h.provision_version_id in eligible
        ][:limit]
        re_ranked = [h.model_copy(update={"rank": idx + 1}) for idx, h in enumerate(filtered)]
        return FullTextSearchResult(
            corpus_release_id=corpus_release_id,
            total_hits=len(re_ranked),
            results=re_ranked,
        )


class JavaFullTextSearchClient:
    """HTTP client calling Java Spring Boot's PostgreSQL FTS internal endpoint."""

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.JAVA_BACKEND_URL.rstrip("/")
        self._transport = transport

    def search_chunks(
        self,
        query: str,
        corpus_release_id: str,
        eligible_provision_version_ids: Sequence[str],
        limit: int = 10,
    ) -> FullTextSearchResult:
        eligible_list = [str(v).strip() for v in eligible_provision_version_ids if str(v).strip()]
        if not eligible_list:
            return FullTextSearchResult(corpus_release_id=corpus_release_id)

        url = f"{self._base_url}/api/internal/chunks/search"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._settings.INTERNAL_API_TOKEN:
            headers["X-Internal-Token"] = self._settings.INTERNAL_API_TOKEN

        payload = {
            "corpus_release_id": corpus_release_id,
            "eligible_provision_version_ids": eligible_list,
            "query": query,
            "limit": limit,
        }
        try:
            with httpx.Client(
                timeout=self._settings.REQUEST_TIMEOUT_SECONDS,
                transport=self._transport,
            ) as client:
                resp = client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise DependencyUnavailableError(
                f"PostgreSQL full-text search via Java failed: {exc}",
                details={"url": url, "corpus_release_id": corpus_release_id},
            ) from exc

        if resp.status_code != 200:
            raise DependencyUnavailableError(
                f"Java full-text search returned HTTP {resp.status_code}",
                details={"url": url, "status_code": resp.status_code, "body": resp.text[:300]},
            )

        data = resp.json()
        return FullTextSearchResult(
            corpus_release_id=str(data.get("corpus_release_id", corpus_release_id)),
            search_config=str(data.get("search_config", "english")),
            total_hits=int(data.get("total_hits", 0)),
            results=[FullTextHit(**item) for item in data.get("results", [])],
            exact_identifier_matches=[FullTextHit(**item) for item in data.get("exact_identifier_matches", [])],
        )
