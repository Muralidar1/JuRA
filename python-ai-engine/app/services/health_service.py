"""
app/services/health_service.py

Readiness checks for required external dependencies (PostgreSQL and Qdrant).
Never reports ready if any required dependency is unavailable.
"""

from __future__ import annotations

import logging
import socket
import urllib.error
import urllib.request

from app.config.settings import Settings
from app.models.contracts import DependencyStatus, ReadinessResponse

logger = logging.getLogger(__name__)


class HealthService:
    """Checks connectivity to required infrastructure dependencies."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def check_postgres(self) -> DependencyStatus:
        """Verify PostgreSQL TCP reachability."""
        host, port = self._settings.postgres_endpoint()
        timeout = self._settings.DEPENDENCY_CHECK_TIMEOUT_SECONDS
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return DependencyStatus(name="postgresql", available=True, detail="reachable")
        except OSError as exc:
            logger.warning("PostgreSQL readiness check failed (%s:%s): %s", host, port, exc)
            return DependencyStatus(
                name="postgresql",
                available=False,
                detail=f"unreachable at {host}:{port}",
            )

    def check_qdrant(self) -> DependencyStatus:
        """Verify Qdrant HTTP readiness endpoint."""
        url = f"{self._settings.qdrant_base_url()}/readyz"
        timeout = self._settings.DEPENDENCY_CHECK_TIMEOUT_SECONDS
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return DependencyStatus(name="qdrant", available=True, detail="ready")
                return DependencyStatus(
                    name="qdrant",
                    available=False,
                    detail=f"unexpected status {resp.status}",
                )
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.warning("Qdrant readiness check failed (%s): %s", url, exc)
            return DependencyStatus(
                name="qdrant",
                available=False,
                detail=f"unreachable at {self._settings.qdrant_base_url()}",
            )

    def check_readiness(self) -> ReadinessResponse:
        """Aggregate readiness across all required dependencies."""
        dependencies = [self.check_postgres(), self.check_qdrant()]
        all_ready = all(dep.available for dep in dependencies)
        return ReadinessResponse(
            ready=all_ready,
            status="ready" if all_ready else "not_ready",
            dependencies=dependencies,
        )
