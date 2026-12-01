"""
app/config/settings.py

Validated configuration management for the JuRA Python AI Engine.
Loads environment variables (via .env if python-dotenv is installed) and
validates all required settings without hardcoding secrets.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


_DEFAULT_BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
AllowedLlmProvider = Literal["gemini", "openai", "anthropic", "ollama", "none"]
AllowedDistanceMetric = Literal["Cosine", "Dot", "Euclid"]


class Settings(BaseModel):
    """Application settings loaded from environment variables."""

    # Service metadata
    APP_NAME: str = Field(default="JuRA AI / RAG Engine")
    APP_VERSION: str = Field(default="2.0.0")
    ENVIRONMENT: str = Field(default="development")
    LOG_LEVEL: str = Field(default="INFO")

    # Paths (preserved for existing ingestion/legal-data modules)
    BASE_DIR: Path = Field(default=_DEFAULT_BASE_DIR)
    LEGAL_DATA_DIR: Path = Field(default=_DEFAULT_BASE_DIR / "legal-data")
    CONSTITUTION_DIR: Path = Field(default=_DEFAULT_BASE_DIR / "legal-data" / "constitution")
    CURRENT_LAWS_DIR: Path = Field(default=_DEFAULT_BASE_DIR / "legal-data" / "current-laws")
    HISTORICAL_LAWS_DIR: Path = Field(default=_DEFAULT_BASE_DIR / "legal-data" / "historical-laws")

    # PostgreSQL connection
    DATABASE_URL: Optional[str] = Field(default=None)
    POSTGRES_HOST: str = Field(default="localhost")
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    POSTGRES_DB: str = Field(default="jura_db")

    # Qdrant connection
    QDRANT_HOST: str = Field(default="localhost")
    QDRANT_PORT: int = Field(default=6333, ge=1, le=65535)
    QDRANT_URL: Optional[str] = Field(default=None)
    QDRANT_API_KEY: Optional[str] = Field(default=None, repr=False)
    QDRANT_COLLECTION_NAME: str = Field(default="jura_legal_chunks")
    QDRANT_DISTANCE_METRIC: AllowedDistanceMetric = Field(default="Cosine")

    # Embedding configuration
    EMBEDDING_MODEL_NAME: str = Field(default="sentence-transformers/all-MiniLM-L6-v2")
    EMBEDDING_MODEL_REVISION: Optional[str] = Field(default=None)
    EMBEDDING_DIMENSION: int = Field(default=384, gt=0)
    EMBEDDING_BATCH_SIZE: int = Field(default=32, gt=0)
    EMBEDDING_NORMALIZE: bool = Field(default=True)

    # Chunking
    MAX_CHUNK_CHARS: int = Field(default=1500, gt=0)

    # LLM configuration (never hardcode API keys)
    LLM_PROVIDER: AllowedLlmProvider = Field(default="none")
    LLM_API_KEY: Optional[str] = Field(default=None, repr=False)
    LLM_MODEL_NAME: str = Field(default="gemini-2.0-flash")
    LLM_BASE_URL: Optional[str] = Field(default=None)

    # Java Spring Boot internal API (authoritative legal corpus & chunk hydration)
    JAVA_BACKEND_URL: str = Field(default="http://localhost:8080")
    INTERNAL_API_TOKEN: Optional[str] = Field(default=None, repr=False)

    # RAG & retrieval configuration
    MAX_QUERY_LENGTH: int = Field(default=2000, gt=0)
    RAG_TOP_K: int = Field(default=5, ge=1, le=50)
    RAG_MIN_SCORE: float = Field(default=0.25, ge=-1.0, le=1.0)
    RAG_CONTEXT_TOKEN_BUDGET: int = Field(default=3000, gt=0)

    # Phase 8: Hybrid retrieval, RRF, and controlled relation expansion
    HYBRID_RETRIEVAL_ENABLED: bool = Field(default=False)
    SEMANTIC_TOP_K: Optional[int] = Field(default=None, ge=1, le=50)
    FULLTEXT_TOP_K: int = Field(default=10, ge=1, le=50)
    RRF_K: int = Field(default=60, gt=0)
    FINAL_EVIDENCE_LIMIT: Optional[int] = Field(default=None, ge=1, le=50)
    RELATION_EXPANSION_ENABLED: bool = Field(default=False)
    MAX_RELATION_EXPANSIONS: int = Field(default=5, ge=0, le=20)

    # Timeouts
    REQUEST_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0)
    DEPENDENCY_CHECK_TIMEOUT_SECONDS: float = Field(default=2.0, gt=0)

    # Idempotency (Phase 6)
    IDEMPOTENCY_DB_PATH: Optional[str] = Field(default=None)
    IDEMPOTENCY_TTL_SECONDS: int = Field(default=3600, gt=0)
    IDEMPOTENCY_MAX_ENTRIES: int = Field(default=10000, gt=0)

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}, got '{value}'")
        return normalized

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        parsed = urlparse(value)
        if not parsed.scheme.startswith("postgres") or not parsed.hostname:
            raise ValueError("DATABASE_URL must be a valid PostgreSQL connection URL")
        return value

    @model_validator(mode="after")
    def validate_llm_key_when_remote_provider(self) -> "Settings":
        if self.LLM_PROVIDER in {"gemini", "openai", "anthropic"} and not self.LLM_API_KEY:
            raise ValueError(
                f"LLM_API_KEY must be set when LLM_PROVIDER is '{self.LLM_PROVIDER}'"
            )
        if self.ENVIRONMENT.strip().lower() in {"prod", "production"} and not (
            self.INTERNAL_API_TOKEN and self.INTERNAL_API_TOKEN.strip()
        ):
            raise ValueError(
                "INTERNAL_API_TOKEN must be set when ENVIRONMENT is production"
            )
        return self

    def postgres_endpoint(self) -> tuple[str, int]:
        """Resolve PostgreSQL host and port from DATABASE_URL or POSTGRES_* vars."""
        if self.DATABASE_URL:
            parsed = urlparse(self.DATABASE_URL)
            return parsed.hostname or self.POSTGRES_HOST, parsed.port or 5432
        return self.POSTGRES_HOST, self.POSTGRES_PORT

    def qdrant_base_url(self) -> str:
        """Resolve the Qdrant HTTP base URL."""
        if self.QDRANT_URL:
            return self.QDRANT_URL.rstrip("/")
        return f"http://{self.QDRANT_HOST}:{self.QDRANT_PORT}"


def load_settings() -> Settings:
    """Build and validate Settings from current environment variables."""
    return Settings(
        APP_NAME=os.getenv("APP_NAME", "JuRA AI / RAG Engine"),
        APP_VERSION=os.getenv("APP_VERSION", "2.0.0"),
        ENVIRONMENT=os.getenv("ENVIRONMENT", "development"),
        LOG_LEVEL=os.getenv("LOG_LEVEL", "INFO"),
        DATABASE_URL=os.getenv("DATABASE_URL") or None,
        POSTGRES_HOST=os.getenv("POSTGRES_HOST", "localhost"),
        POSTGRES_PORT=int(os.getenv("POSTGRES_PORT", "5432")),
        POSTGRES_DB=os.getenv("POSTGRES_DB", "jura_db"),
        QDRANT_HOST=os.getenv("QDRANT_HOST", "localhost"),
        QDRANT_PORT=int(os.getenv("QDRANT_PORT", "6333")),
        QDRANT_URL=os.getenv("QDRANT_URL") or None,
        QDRANT_API_KEY=os.getenv("QDRANT_API_KEY") or None,
        QDRANT_COLLECTION_NAME=os.getenv("QDRANT_COLLECTION_NAME", "jura_legal_chunks"),
        QDRANT_DISTANCE_METRIC=os.getenv("QDRANT_DISTANCE_METRIC", "Cosine"),
        EMBEDDING_MODEL_NAME=os.getenv(
            "EMBEDDING_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2"
        ),
        EMBEDDING_MODEL_REVISION=os.getenv("EMBEDDING_MODEL_REVISION") or None,
        EMBEDDING_DIMENSION=int(os.getenv("EMBEDDING_DIMENSION", "384")),
        EMBEDDING_BATCH_SIZE=int(os.getenv("EMBEDDING_BATCH_SIZE", "32")),
        EMBEDDING_NORMALIZE=os.getenv("EMBEDDING_NORMALIZE", "true").strip().lower()
        in {"1", "true", "yes", "on"},
        MAX_CHUNK_CHARS=int(os.getenv("MAX_CHUNK_CHARS", "1500")),
        LLM_PROVIDER=os.getenv("LLM_PROVIDER", "none").lower(),
        LLM_API_KEY=os.getenv("LLM_API_KEY") or None,
        LLM_MODEL_NAME=os.getenv("LLM_MODEL_NAME", "gemini-2.0-flash"),
        LLM_BASE_URL=os.getenv("LLM_BASE_URL") or None,
        JAVA_BACKEND_URL=os.getenv("JAVA_BACKEND_URL", "http://localhost:8080"),
        INTERNAL_API_TOKEN=os.getenv("INTERNAL_API_TOKEN") or None,
        MAX_QUERY_LENGTH=int(os.getenv("MAX_QUERY_LENGTH", "2000")),
        RAG_TOP_K=int(os.getenv("RAG_TOP_K", "5")),
        RAG_MIN_SCORE=float(os.getenv("RAG_MIN_SCORE", "0.25")),
        RAG_CONTEXT_TOKEN_BUDGET=int(os.getenv("RAG_CONTEXT_TOKEN_BUDGET", "3000")),
        HYBRID_RETRIEVAL_ENABLED=os.getenv("HYBRID_RETRIEVAL_ENABLED", "false").strip().lower()
        in {"1", "true", "yes", "on"},
        SEMANTIC_TOP_K=int(os.getenv("SEMANTIC_TOP_K")) if os.getenv("SEMANTIC_TOP_K") else None,
        FULLTEXT_TOP_K=int(os.getenv("FULLTEXT_TOP_K", "10")),
        RRF_K=int(os.getenv("RRF_K", "60")),
        FINAL_EVIDENCE_LIMIT=int(os.getenv("FINAL_EVIDENCE_LIMIT"))
        if os.getenv("FINAL_EVIDENCE_LIMIT")
        else None,
        RELATION_EXPANSION_ENABLED=os.getenv("RELATION_EXPANSION_ENABLED", "false").strip().lower()
        in {"1", "true", "yes", "on"},
        MAX_RELATION_EXPANSIONS=int(os.getenv("MAX_RELATION_EXPANSIONS", "5")),
        REQUEST_TIMEOUT_SECONDS=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30.0")),
        DEPENDENCY_CHECK_TIMEOUT_SECONDS=float(
            os.getenv("DEPENDENCY_CHECK_TIMEOUT_SECONDS", "2.0")
        ),
    )


settings: Settings = load_settings()
