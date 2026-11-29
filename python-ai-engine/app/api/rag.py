"""
app/api/rag.py

Phase 5 Basic RAG endpoint:
  POST /rag/query -> BasicRagService.answer_question()
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.models.rag_contracts import BasicRagRequest, BasicRagResponse
from app.rag.rag_service import BasicRagService

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/query", response_model=BasicRagResponse)
def rag_query(payload: BasicRagRequest, request: Request) -> BasicRagResponse:
    """Execute the Phase 5 basic RAG pipeline for a legal research question."""
    rag_service: BasicRagService = request.app.state.rag_service
    return rag_service.answer_question(payload)
