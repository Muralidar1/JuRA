"""
app/main.py

FastAPI application entry point for the JuRA Python AI Engine.
Handles startup/shutdown lifecycle, structured logging, exception handling,
and health/readiness endpoints.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
import tempfile
from typing import AsyncIterator, Optional

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.rag import router as rag_router
from app.config.logging import configure_logging
from app.config.settings import Settings, settings as default_settings
from app.embeddings.embedding_service import EmbeddingService
from app.rag.idempotency import QueryIdempotencyStore
from app.rag.rag_service import BasicRagService
from app.retrieval.fulltext_client import JavaFullTextSearchClient
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.relation_client import JavaRelationExpansionClient
from app.retrieval.retriever import JavaChunkHydrationResolver, SemanticRetriever
from app.services.health_service import HealthService
from app.utils.exceptions import register_exception_handlers
from app.vectorstore.qdrant_service import QdrantVectorStoreService

logger = logging.getLogger(__name__)


def create_app(settings_override: Optional[Settings] = None) -> FastAPI:
    """Application factory for JuRA Python AI Engine."""
    app_settings = settings_override or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(app_settings.LOG_LEVEL)
        logger.info(
            "Starting %s v%s (env=%s)",
            app_settings.APP_NAME,
            app_settings.APP_VERSION,
            app_settings.ENVIRONMENT,
        )
        try:
            yield
        finally:
            logger.info("Shutting down %s", app_settings.APP_NAME)

    application = FastAPI(
        title=app_settings.APP_NAME,
        description="Internal FastAPI AI / RAG service for temporal-aware legal research",
        version=app_settings.APP_VERSION,
        lifespan=lifespan,
    )

    # Ensure state is initialized even if routes are inspected outside lifespan
    application.state.settings = app_settings
    application.state.health_service = HealthService(app_settings)
    application.state.embedding_service = EmbeddingService(app_settings)
    application.state.qdrant_service = QdrantVectorStoreService(app_settings)
    application.state.chunk_hydration_resolver = JavaChunkHydrationResolver(app_settings)
    application.state.semantic_retriever = SemanticRetriever(
        app_settings,
        application.state.embedding_service,
        application.state.qdrant_service,
        text_resolver=application.state.chunk_hydration_resolver,
    )
    if app_settings.IDEMPOTENCY_DB_PATH:
        idemp_path: Optional[Path] = Path(app_settings.IDEMPOTENCY_DB_PATH)
    elif app_settings.ENVIRONMENT == "test":
        idemp_path = Path(tempfile.mkdtemp(prefix="jura_test_idemp_")) / "idempotency.sqlite3"
    else:
        idemp_path = None
    application.state.idempotency_store = QueryIdempotencyStore(
        db_path=idemp_path,
        ttl_seconds=app_settings.IDEMPOTENCY_TTL_SECONDS,
        max_entries=app_settings.IDEMPOTENCY_MAX_ENTRIES,
    )
    application.state.fulltext_client = JavaFullTextSearchClient(app_settings)
    application.state.relation_client = JavaRelationExpansionClient(app_settings)
    application.state.hybrid_retriever = HybridRetriever(
        app_settings,
        application.state.semantic_retriever,
        fulltext_client=application.state.fulltext_client,
        relation_client=application.state.relation_client,
    )
    application.state.rag_service = BasicRagService(
        app_settings,
        application.state.semantic_retriever,
        idempotency_store=application.state.idempotency_store,
        hybrid_retriever=application.state.hybrid_retriever,
    )

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(rag_router)

    return application


app = create_app()
