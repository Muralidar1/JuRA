"""
app/embeddings/embedding_service.py

Sentence-transformers embedding service for JuRA Phase 4.
Loads the configured model once, validates input text and output vector
dimensions, and applies identical preprocessing for ingestion and query
embeddings.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Optional, Sequence

from pydantic import BaseModel

from app.config.settings import Settings
from app.utils.exceptions import ConfigurationError, JuraServiceError

logger = logging.getLogger(__name__)


class EmbeddingModelInfo(BaseModel):
    """Metadata describing the active embedding model instance."""

    model_name: str
    revision: Optional[str] = None
    revision_pinned: bool = False
    reproducibility_warning: Optional[str] = None
    dimension: int
    normalize_embeddings: bool
    batch_size: int


def preprocess_embedding_text(text: str) -> str:
    """
    Canonical preprocessing shared by both document chunk ingestion and
    future query embedding. Rejects non-string or empty/whitespace-only inputs.
    """
    if not isinstance(text, str):
        raise ValueError("Embedding input must be a string")
    normalized = " ".join(text.split())
    if not normalized:
        raise ValueError("Embedding input text cannot be empty or whitespace-only")
    return normalized


class EmbeddingService:
    """Reusable, thread-safe embedding service backed by sentence-transformers."""

    def __init__(
        self,
        settings: Settings,
        model: Optional[Any] = None,
        model_loader: Optional[Callable[[str, Optional[str]], Any]] = None,
    ) -> None:
        self._settings = settings
        self._model: Optional[Any] = model
        self._model_loader = model_loader
        self._lock = threading.Lock()
        self._model_info: Optional[EmbeddingModelInfo] = None

        if self._model is not None:
            self._model_info = self._validate_loaded_model(self._model)

    @property
    def model_info(self) -> EmbeddingModelInfo:
        """Return metadata for the loaded model (loading it once if needed)."""
        self.load_model()
        assert self._model_info is not None
        return self._model_info

    def is_loaded(self) -> bool:
        """Return whether the underlying model has already been loaded."""
        return self._model is not None

    def load_model(self) -> Any:
        """Load and validate the configured embedding model once."""
        if self._model is not None:
            return self._model

        with self._lock:
            if self._model is not None:
                return self._model

            model_name = self._settings.EMBEDDING_MODEL_NAME
            revision = self._settings.EMBEDDING_MODEL_REVISION
            logger.info(
                "Loading embedding model '%s' (revision=%s)",
                model_name,
                revision or "default",
            )
            try:
                if self._model_loader is not None:
                    loaded = self._model_loader(model_name, revision)
                else:
                    from sentence_transformers import SentenceTransformer

                    kwargs: dict[str, Any] = {}
                    if revision:
                        kwargs["revision"] = revision
                    loaded = SentenceTransformer(model_name, **kwargs)
            except ConfigurationError:
                raise
            except Exception as exc:
                logger.exception("Failed to load embedding model '%s'", model_name)
                raise JuraServiceError(
                    message=f"Failed to load embedding model '{model_name}': {exc}",
                    status_code=500,
                    error_code="EMBEDDING_MODEL_LOAD_ERROR",
                    details={"model_name": model_name, "revision": revision},
                ) from exc

            self._model_info = self._validate_loaded_model(loaded)
            self._model = loaded
            return self._model

    def _validate_loaded_model(self, model: Any) -> EmbeddingModelInfo:
        """Verify the loaded model's dimension matches explicit configuration."""
        dim_getter = getattr(model, "get_sentence_embedding_dimension", None)
        if not callable(dim_getter):
            raise ConfigurationError(
                "Loaded embedding model does not expose get_sentence_embedding_dimension()",
                details={"model_name": self._settings.EMBEDDING_MODEL_NAME},
            )

        actual_dim = dim_getter()
        if not isinstance(actual_dim, int) or actual_dim <= 0:
            raise ConfigurationError(
                f"Invalid embedding dimension reported by model: {actual_dim!r}",
                details={"model_name": self._settings.EMBEDDING_MODEL_NAME},
            )

        if actual_dim != self._settings.EMBEDDING_DIMENSION:
            raise ConfigurationError(
                f"Embedding dimension mismatch for '{self._settings.EMBEDDING_MODEL_NAME}': "
                f"configured EMBEDDING_DIMENSION={self._settings.EMBEDDING_DIMENSION}, "
                f"actual model dimension={actual_dim}",
                details={
                    "model_name": self._settings.EMBEDDING_MODEL_NAME,
                    "configured_dimension": self._settings.EMBEDDING_DIMENSION,
                    "actual_dimension": actual_dim,
                },
            )

        configured_revision = self._settings.EMBEDDING_MODEL_REVISION
        detected_revision = self._extract_model_revision(model)
        if configured_revision and detected_revision and configured_revision != detected_revision:
            raise ConfigurationError(
                f"Loaded model revision '{detected_revision}' does not match configured "
                f"EMBEDDING_MODEL_REVISION='{configured_revision}'",
                details={
                    "model_name": self._settings.EMBEDDING_MODEL_NAME,
                    "configured_revision": configured_revision,
                    "detected_revision": detected_revision,
                },
            )

        resolved_revision = configured_revision or detected_revision
        revision_pinned = bool(configured_revision)
        reproducibility_warning: Optional[str] = None
        if not revision_pinned:
            reproducibility_warning = (
                "EMBEDDING_MODEL_REVISION is not pinned in configuration; "
                "upstream model updates may affect vector reproducibility."
            )
            logger.warning(reproducibility_warning)

        return EmbeddingModelInfo(
            model_name=self._settings.EMBEDDING_MODEL_NAME,
            revision=resolved_revision,
            revision_pinned=revision_pinned,
            reproducibility_warning=reproducibility_warning,
            dimension=actual_dim,
            normalize_embeddings=self._settings.EMBEDDING_NORMALIZE,
            batch_size=self._settings.EMBEDDING_BATCH_SIZE,
        )

    @staticmethod
    def _extract_model_revision(model: Any) -> Optional[str]:
        card_data = getattr(model, "model_card_data", None)
        if card_data is not None:
            rev = getattr(card_data, "base_model_revision", None)
            if isinstance(rev, str) and rev.strip():
                return rev.strip()
        return None

    def embed_texts(
        self,
        texts: Sequence[str],
        batch_size: Optional[int] = None,
    ) -> list[list[float]]:
        """Preprocess and encode a sequence of texts into validated float vectors."""
        if not isinstance(texts, (list, tuple)) and not hasattr(texts, "__iter__"):
            raise JuraServiceError(
                message="texts must be a sequence of strings",
                status_code=400,
                error_code="INVALID_EMBEDDING_INPUT",
            )

        text_list = list(texts)
        if not text_list:
            raise JuraServiceError(
                message="Cannot embed an empty list of texts",
                status_code=400,
                error_code="INVALID_EMBEDDING_INPUT",
            )

        effective_batch_size = batch_size or self._settings.EMBEDDING_BATCH_SIZE
        if effective_batch_size <= 0:
            raise JuraServiceError(
                message="batch_size must be a positive integer",
                status_code=400,
                error_code="INVALID_EMBEDDING_INPUT",
            )

        preprocessed: list[str] = []
        for idx, item in enumerate(text_list):
            try:
                preprocessed.append(preprocess_embedding_text(item))
            except ValueError as exc:
                raise JuraServiceError(
                    message=f"Invalid embedding input at index {idx}: {exc}",
                    status_code=400,
                    error_code="INVALID_EMBEDDING_INPUT",
                    details={"index": idx},
                ) from exc

        model = self.load_model()
        expected_dim = self._settings.EMBEDDING_DIMENSION
        vectors: list[list[float]] = []

        for start in range(0, len(preprocessed), effective_batch_size):
            batch = preprocessed[start : start + effective_batch_size]
            try:
                encoded = model.encode(
                    batch,
                    batch_size=effective_batch_size,
                    normalize_embeddings=self._settings.EMBEDDING_NORMALIZE,
                    convert_to_numpy=True,
                )
            except Exception as exc:
                logger.exception("Embedding encoding failed for batch starting at %d", start)
                raise JuraServiceError(
                    message=f"Embedding encoding failed: {exc}",
                    status_code=500,
                    error_code="EMBEDDING_ENCODING_ERROR",
                ) from exc

            batch_vectors = encoded.tolist() if hasattr(encoded, "tolist") else list(encoded)
            if len(batch_vectors) != len(batch):
                raise JuraServiceError(
                    message=(
                        f"Embedding output count mismatch: expected {len(batch)}, "
                        f"got {len(batch_vectors)}"
                    ),
                    status_code=500,
                    error_code="EMBEDDING_OUTPUT_ERROR",
                )

            for vec in batch_vectors:
                float_vec = [float(v) for v in vec]
                if len(float_vec) != expected_dim:
                    raise JuraServiceError(
                        message=(
                            f"Embedding vector dimension mismatch: expected {expected_dim}, "
                            f"got {len(float_vec)}"
                        ),
                        status_code=500,
                        error_code="EMBEDDING_DIMENSION_MISMATCH",
                    )
                vectors.append(float_vec)

        return vectors

    def embed_text(self, text: str) -> list[float]:
        """Preprocess and encode a single text string."""
        return self.embed_texts([text])[0]
