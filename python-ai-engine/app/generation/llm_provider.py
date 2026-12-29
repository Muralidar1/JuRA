"""
app/generation/llm_provider.py

Configurable LLM provider abstraction for JuRA Phase 5.
Supports Gemini, OpenAI, and Ollama (OpenAI-compatible) via httpx without
hardcoding API keys.
"""

from __future__ import annotations

import logging
from typing import Any, Optional, Protocol

import httpx

from app.config.settings import Settings
from app.utils.exceptions import ConfigurationError, JuraServiceError

logger = logging.getLogger(__name__)


class LlmProvider(Protocol):
    """Protocol for configurable LLM generation providers."""

    provider_name: str
    model_name: str

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
    ) -> str:
        ...


class GeminiLlmProvider:
    """Google Gemini REST API provider using httpx."""

    provider_name = "gemini"

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-2.0-flash",
        base_url: Optional[str] = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ConfigurationError("LLM_API_KEY is required for GeminiLlmProvider")
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
    ) -> str:
        url = f"{self._base_url}/models/{self.model_name}:generateContent"
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.post(
                    url,
                    headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise JuraServiceError(
                message=f"Gemini request timed out after {timeout_seconds}s",
                status_code=504,
                error_code="LLM_TIMEOUT",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise JuraServiceError(
                message=f"Gemini provider returned HTTP {exc.response.status_code}",
                status_code=502,
                error_code="LLM_PROVIDER_ERROR",
                details={"status_code": exc.response.status_code},
            ) from exc
        except Exception as exc:
            raise JuraServiceError(
                message=f"Gemini provider error: {exc}",
                status_code=502,
                error_code="LLM_PROVIDER_ERROR",
            ) from exc

        try:
            candidates = data["candidates"]
            return str(candidates[0]["content"]["parts"][0]["text"])
        except (KeyError, IndexError, TypeError) as exc:
            raise JuraServiceError(
                message="Gemini response missing expected candidate text",
                status_code=502,
                error_code="INVALID_LLM_OUTPUT",
            ) from exc


class OpenAICompatibleLlmProvider:
    """OpenAI / Ollama-compatible chat completions provider using httpx."""

    def __init__(
        self,
        provider_name: str,
        model_name: str,
        base_url: str,
        api_key: Optional[str] = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
    ) -> str:
        url = f"{self._base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload: dict[str, Any] = {
            "model": self.model_name,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise JuraServiceError(
                message=f"{self.provider_name} request timed out after {timeout_seconds}s",
                status_code=504,
                error_code="LLM_TIMEOUT",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise JuraServiceError(
                message=f"{self.provider_name} returned HTTP {exc.response.status_code}",
                status_code=502,
                error_code="LLM_PROVIDER_ERROR",
                details={"status_code": exc.response.status_code},
            ) from exc
        except Exception as exc:
            raise JuraServiceError(
                message=f"{self.provider_name} provider error: {exc}",
                status_code=502,
                error_code="LLM_PROVIDER_ERROR",
            ) from exc

        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise JuraServiceError(
                message=f"{self.provider_name} response missing choices[0].message.content",
                status_code=502,
                error_code="INVALID_LLM_OUTPUT",
            ) from exc


def build_llm_provider(settings: Settings) -> LlmProvider:
    """Instantiate the configured LLM provider from validated Settings."""
    provider = settings.LLM_PROVIDER
    if provider == "none":
        raise ConfigurationError(
            "LLM_PROVIDER is set to 'none'; configure a supported provider (gemini, openai, ollama) to run RAG generation."
        )
    if provider == "gemini":
        if not settings.LLM_API_KEY:
            raise ConfigurationError("LLM_API_KEY must be set for gemini provider")
        return GeminiLlmProvider(
            api_key=settings.LLM_API_KEY,
            model_name=settings.LLM_MODEL_NAME,
            base_url=settings.LLM_BASE_URL,
        )
    if provider == "openai":
        if not settings.LLM_API_KEY:
            raise ConfigurationError("LLM_API_KEY must be set for openai provider")
        return OpenAICompatibleLlmProvider(
            provider_name="openai",
            model_name=settings.LLM_MODEL_NAME,
            base_url=settings.LLM_BASE_URL or "https://api.openai.com/v1",
            api_key=settings.LLM_API_KEY,
        )
    if provider == "ollama":
        return OpenAICompatibleLlmProvider(
            provider_name="ollama",
            model_name=settings.LLM_MODEL_NAME,
            base_url=settings.LLM_BASE_URL or "http://localhost:11434/v1",
            api_key=settings.LLM_API_KEY,
        )
    raise ConfigurationError(
        f"LLM_PROVIDER '{provider}' is not implemented in Phase 5 (supported: gemini, openai, ollama)"
    )
