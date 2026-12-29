"""
app/models/contracts.py

Pydantic v2 request and response contracts for:
- Health & Readiness endpoints
- Error responses
- Future operations (Document ingestion, Retrieval, RAG query, Evidence retrieval)
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DependencyStatus(BaseModel):
    """Health status of a single external dependency."""

    name: str
    available: bool
    detail: Optional[str] = None


class HealthResponse(BaseModel):
    """Liveness response for GET /health."""

    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ReadinessResponse(BaseModel):
    """Readiness response for GET /ready."""

    ready: bool
    status: Literal["ready", "not_ready"]
    dependencies: list[DependencyStatus]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ErrorResponse(BaseModel):
    """Standardized error payload returned by exception handlers."""

    error_code: str
    message: str
    path: str
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Future Phase Contracts (Models only — no fake endpoint implementations)
# ---------------------------------------------------------------------------


class IngestionRequest(BaseModel):
    """Contract for ingesting a verified source document into a corpus release."""

    source_document_id: UUID
    corpus_release_id: UUID
    instrument_code: str = Field(..., min_length=1)
    file_path: str = Field(..., min_length=1)
    overwrite_existing: bool = False


class IngestionResponse(BaseModel):
    """Contract for ingestion pipeline output."""

    source_document_id: UUID
    corpus_release_id: UUID
    chunks_created: int = Field(..., ge=0)
    status: Literal["INGESTED", "REJECTED", "FAILED"]
    message: str


class RetrievalRequest(BaseModel):
    """Contract for hybrid retrieval scoped to an immutable corpus release."""

    query: str = Field(..., min_length=1, max_length=2000)
    corpus_release_id: UUID
    allowed_provision_version_ids: Optional[list[UUID]] = None
    as_of_date: Optional[date] = None
    limit: int = Field(default=5, ge=1, le=20)


class RetrievedEvidenceItem(BaseModel):
    """Single retrieved legal evidence chunk preserving full provenance."""

    evidence_id: str
    provision_version_id: UUID
    instrument_code: str
    provision_label: str
    source_document_id: UUID
    source_location: Optional[str] = None
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    legal_status: str
    score: float
    text: str


class RetrievalResponse(BaseModel):
    """Contract for retrieval output."""

    query: str
    corpus_release_id: UUID
    items: list[RetrievedEvidenceItem] = Field(default_factory=list)


class CitationRecord(BaseModel):
    """Traceable citation backed by stored source metadata."""

    evidence_id: str
    provision_version_id: UUID
    source_document_id: UUID
    document_title: str
    provision_label: str
    source_location: Optional[str] = None
    official_source_url: Optional[str] = None


class RagQueryRequest(BaseModel):
    """Contract for evidence-grounded RAG query orchestrated by Spring Boot."""

    query: str = Field(..., min_length=1, max_length=2000)
    corpus_release_id: UUID
    allowed_provision_version_ids: list[UUID] = Field(default_factory=list)
    as_of_date: Optional[date] = None
    limit: int = Field(default=5, ge=1, le=20)


class RagQueryResponse(BaseModel):
    """Contract for RAG answer with mandatory evidence grounding and abstention support."""

    query: str
    corpus_release_id: UUID
    answer: str
    abstained: bool = False
    abstention_reason: Optional[str] = None
    citations: list[CitationRecord] = Field(default_factory=list)
    retrieved_evidence: list[RetrievedEvidenceItem] = Field(default_factory=list)


class EvidenceRetrievalRequest(BaseModel):
    """Contract for fetching specific stored evidence records by ID."""

    corpus_release_id: UUID
    evidence_ids: list[str] = Field(..., min_length=1, max_length=50)


class EvidenceRetrievalResponse(BaseModel):
    """Contract for returning stored evidence records."""

    corpus_release_id: UUID
    items: list[RetrievedEvidenceItem] = Field(default_factory=list)
