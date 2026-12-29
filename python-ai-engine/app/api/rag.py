"""
app/api/rag.py

Phase 5/6 RAG endpoint:
  POST /rag/query -> BasicRagService.answer_question()
"""

from __future__ import annotations

import hmac
import logging
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Request, Response, status

from app.models.rag_contracts import BasicRagRequest, BasicRagResponse
from app.rag.rag_service import BasicRagService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/rag", tags=["rag"])
_DEV_OR_TEST_ENVS = {"development", "dev", "test"}


def _verify_internal_token(request: Request, provided_token: Optional[str]) -> None:
    app_settings = request.app.state.settings
    expected = (app_settings.INTERNAL_API_TOKEN or "").strip()
    env = (app_settings.ENVIRONMENT or "").strip().lower()
    if not expected:
        if env in _DEV_OR_TEST_ENVS:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Internal API authentication is not configured",
        )
    if not provided_token or not hmac.compare_digest(provided_token.strip(), expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing internal service token",
        )


@router.post("/query", response_model=BasicRagResponse)
def rag_query(
    payload: BasicRagRequest,
    request: Request,
    response: Response,
    x_correlation_id: Optional[str] = Header(default=None, alias="X-Correlation-ID"),
    x_internal_token: Optional[str] = Header(default=None, alias="X-Internal-Token"),
) -> BasicRagResponse:
    """Execute the Phase 5/6 RAG pipeline for a legal research question."""
    _verify_internal_token(request, x_internal_token)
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
