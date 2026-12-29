"""
tests/test_foundation.py

Phase 2 tests for JuRA Python AI Engine foundation:
- Application startup
- Health endpoint (GET /health)
- Readiness endpoint (GET /ready)
- Invalid request handling
- Configuration validation
- Exception handling
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config.settings import Settings, load_settings
from app.main import create_app
from app.models.contracts import (
    DependencyStatus,
    EvidenceRetrievalRequest,
    RagQueryRequest,
    ReadinessResponse,
    RetrievalRequest,
)
from app.services.health_service import HealthService
from app.utils.exceptions import DependencyUnavailableError


class _StubHealthService(HealthService):
    def __init__(self, settings: Settings, pg_ok: bool, qdrant_ok: bool) -> None:
        super().__init__(settings)
        self._pg_ok = pg_ok
        self._qdrant_ok = qdrant_ok

    def check_postgres(self) -> DependencyStatus:
        return DependencyStatus(
            name="postgresql",
            available=self._pg_ok,
            detail="reachable" if self._pg_ok else "unreachable",
        )

    def check_qdrant(self) -> DependencyStatus:
        return DependencyStatus(
            name="qdrant",
            available=self._qdrant_ok,
            detail="ready" if self._qdrant_ok else "unreachable",
        )


def test_app_startup_and_health_endpoint() -> None:
    app = create_app(Settings(ENVIRONMENT="test", LOG_LEVEL="INFO"))
    with TestClient(app) as client:
        assert app.state.settings.ENVIRONMENT == "test"
        assert app.state.health_service is not None

        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["service"] == "JuRA AI / RAG Engine"
        assert data["environment"] == "test"


def test_readiness_endpoint_ready_when_all_dependencies_up() -> None:
    test_settings = Settings(ENVIRONMENT="test")
    app = create_app(test_settings)
    app.state.health_service = _StubHealthService(test_settings, pg_ok=True, qdrant_ok=True)

    with TestClient(app) as client:
        # Re-apply stub after lifespan startup
        app.state.health_service = _StubHealthService(test_settings, pg_ok=True, qdrant_ok=True)
        resp = client.get("/ready")
        assert resp.status_code == 200
        body = ReadinessResponse.model_validate(resp.json())
        assert body.ready is True
        assert body.status == "ready"
        assert all(dep.available for dep in body.dependencies)


def test_readiness_endpoint_not_ready_when_postgres_unavailable() -> None:
    test_settings = Settings(ENVIRONMENT="test")
    app = create_app(test_settings)

    with TestClient(app) as client:
        app.state.health_service = _StubHealthService(test_settings, pg_ok=False, qdrant_ok=True)
        resp = client.get("/ready")
        assert resp.status_code == 503
        data = resp.json()
        assert data["ready"] is False
        assert data["status"] == "not_ready"


def test_readiness_endpoint_not_ready_when_qdrant_unavailable() -> None:
    test_settings = Settings(ENVIRONMENT="test")
    app = create_app(test_settings)

    with TestClient(app) as client:
        app.state.health_service = _StubHealthService(test_settings, pg_ok=True, qdrant_ok=False)
        resp = client.get("/ready")
        assert resp.status_code == 503
        data = resp.json()
        assert data["ready"] is False
        assert data["status"] == "not_ready"


def test_configuration_validation_and_secret_masking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValidationError, match="LLM_API_KEY"):
        load_settings()

    monkeypatch.setenv("LLM_API_KEY", "super-secret-value")
    loaded = load_settings()
    assert "super-secret-value" not in repr(loaded)

    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(DATABASE_URL="mysql://localhost/db")

    with pytest.raises(ValidationError, match="LOG_LEVEL"):
        Settings(LOG_LEVEL="VERBOSE")

    with pytest.raises(ValidationError):
        Settings(EMBEDDING_DIMENSION=0)

    with pytest.raises(ValidationError):
        Settings(REQUEST_TIMEOUT_SECONDS=-1.0)


def test_postgres_endpoint_resolution() -> None:
    s1 = Settings(DATABASE_URL="postgresql://user:pass@db.internal:5433/jura_db")
    assert s1.postgres_endpoint() == ("db.internal", 5433)

    s2 = Settings(POSTGRES_HOST="pg-host", POSTGRES_PORT=5432)
    assert s2.postgres_endpoint() == ("pg-host", 5432)


def test_future_contract_invalid_request_validation() -> None:
    with pytest.raises(ValidationError):
        RetrievalRequest(query="", corpus_release_id=uuid4(), limit=5)

    with pytest.raises(ValidationError):
        RetrievalRequest(query="valid", corpus_release_id=uuid4(), limit=50)

    with pytest.raises(ValidationError):
        RagQueryRequest(query="", corpus_release_id=uuid4())

    with pytest.raises(ValidationError):
        EvidenceRetrievalRequest(corpus_release_id=uuid4(), evidence_ids=[])


def test_exception_handling_for_validation_domain_and_unhandled_errors() -> None:
    app = create_app(Settings(ENVIRONMENT="test"))
    test_router = APIRouter()

    @test_router.post("/_test/validate")
    async def _validate(payload: RetrievalRequest) -> dict[str, str]:
        return {"query": payload.query}

    @test_router.get("/_test/dependency-error")
    async def _dep_error() -> None:
        raise DependencyUnavailableError("Qdrant unreachable", details={"host": "localhost"})

    @test_router.get("/_test/unexpected-error")
    async def _unexpected() -> None:
        raise RuntimeError("sensitive internal detail")

    app.include_router(test_router)

    with TestClient(app, raise_server_exceptions=False) as client:
        # 422 validation error
        r_val = client.post("/_test/validate", json={"query": ""})
        assert r_val.status_code == 422
        assert r_val.json()["error_code"] == "VALIDATION_ERROR"

        # 503 domain error
        r_dep = client.get("/_test/dependency-error")
        assert r_dep.status_code == 503
        assert r_dep.json()["error_code"] == "DEPENDENCY_UNAVAILABLE"

        # 500 unhandled error (must not leak internal exception message)
        r_err = client.get("/_test/unexpected-error")
        assert r_err.status_code == 500
        assert r_err.json()["error_code"] == "INTERNAL_SERVER_ERROR"
        assert "sensitive internal detail" not in r_err.text
