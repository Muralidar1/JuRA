"""
app/api/rag.py

Phase 5/6 RAG endpoint:
  POST /rag/query -> BasicRagService.answer_question()
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Header, Request, Response

from app.models.rag_contracts import BasicRagRequest, BasicRagResponse
from app.rag.rag_service import BasicRagService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/query", response_model=BasicRagResponse)
def rag_query(
    payload: BasicRagRequest,
    request: Request,
    response: Response,
    x_correlation_id: Optional[str] = Header(default=None, alias="X-Correlation-ID"),
) -> BasicRagResponse:
    """Execute the Phase 5/6 RAG pipeline for a legal research question."""
    if x_correlation_id:
        response.headers["X-Correlation-ID"] = x_correlation_id
    logger.info(
        "Processing /rag/query correlation_id=%s query_id=%s corpus_release_id=%s",
        x_correlation_id,
        payload.query_id,
        payload.corpus_release_id,
    )
    rag_service: BasicRagService = request.app.state.rag_service
    return rag_service.answer_question(payload)
