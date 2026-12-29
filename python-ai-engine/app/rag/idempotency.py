"""
app/rag/idempotency.py

Durable, multi-process-safe, SQLite-backed query idempotency store for POST /rag/query.
Uses SQLite `BEGIN IMMEDIATE` transactions for cross-process atomicity, SHA-256
request fingerprinting, lease-based stale `IN_PROGRESS` recovery, and bounded
TTL/max-entry eviction.

Deployment constraint: SQLite WAL safely supports multiple worker processes on a
single host sharing the same filesystem. Multi-host horizontal scaling requires a
shared network store (e.g., PostgreSQL or Redis).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from app.models.rag_contracts import BasicRagRequest, BasicRagResponse
from app.utils.exceptions import DependencyUnavailableError, JuraServiceError


class IdempotencyConflictError(JuraServiceError):
    """Raised when a duplicate query_id is reused with a different request payload."""

    def __init__(self, query_id: str) -> None:
        super().__init__(
            message=f"query_id '{query_id}' was already used with a different request payload",
            status_code=409,
            error_code="IDEMPOTENCY_CONFLICT",
            details={"query_id": query_id},
        )


class IdempotencyInProgressError(JuraServiceError):
    """Raised when an identical in-flight request does not finish within the wait window."""

    def __init__(self, query_id: str) -> None:
        super().__init__(
            message=f"Request for query_id '{query_id}' is still in progress",
            status_code=503,
            error_code="IDEMPOTENCY_IN_PROGRESS",
            details={"query_id": query_id},
        )


def compute_request_fingerprint(request: BasicRagRequest) -> str:
    """Compute a deterministic SHA-256 fingerprint of the canonical RAG request."""
    canonical = {
        "query": request.query.strip(),
        "corpus_release_id": request.corpus_release_id.strip(),
        "eligible_provision_version_ids": (
            sorted(str(v).strip() for v in request.eligible_provision_version_ids)
            if request.eligible_provision_version_ids is not None
            else None
        ),
        "top_k": request.top_k,
        "min_score": request.min_score,
        "filters": request.filters,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class QueryIdempotencyStore:
    """
    Multi-process-safe SQLite-backed idempotency store with lease-based stale
    in-progress recovery and bounded TTL/max-entry eviction.
    """

    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        ttl_seconds: int = 3600,
        max_entries: int = 10000,
        lease_seconds: float = 60.0,
    ) -> None:
        resolved = (
            Path(db_path)
            if db_path is not None
            else Path(tempfile.gettempdir()) / "jura_rag_idempotency.sqlite3"
        )
        self._db_path = resolved
        self._ttl_seconds = max(1, ttl_seconds)
        self._max_entries = max(1, max_entries)
        self._lease_seconds = max(1.0, lease_seconds)
        self._thread_lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(
                str(self._db_path),
                timeout=15.0,
                isolation_level=None,
            )
            conn.execute("PRAGMA busy_timeout=15000;")
            conn.execute("PRAGMA journal_mode=WAL;")
            return conn
        except Exception as exc:
            raise DependencyUnavailableError(
                message=f"Idempotency store unavailable: {exc}",
                details={"db_path": str(self._db_path)},
            ) from exc

    def _init_db(self) -> None:
        with self._thread_lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS rag_idempotency (
                        query_id TEXT PRIMARY KEY,
                        fingerprint TEXT NOT NULL,
                        status TEXT NOT NULL,
                        owner_token TEXT,
                        response_json TEXT,
                        created_at REAL NOT NULL,
                        expires_at REAL NOT NULL
                    )
                    """
                )
                # Ensure schema compatibility if an older table existed
                cols = {
                    row[1]
                    for row in conn.execute("PRAGMA table_info(rag_idempotency)").fetchall()
                }
                if "status" not in cols or "owner_token" not in cols:
                    conn.execute("DROP TABLE rag_idempotency")
                    conn.execute(
                        """
                        CREATE TABLE rag_idempotency (
                            query_id TEXT PRIMARY KEY,
                            fingerprint TEXT NOT NULL,
                            status TEXT NOT NULL,
                            owner_token TEXT,
                            response_json TEXT,
                            created_at REAL NOT NULL,
                            expires_at REAL NOT NULL
                        )
                        """
                    )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_rag_idemp_expires ON rag_idempotency (expires_at)"
                )
                conn.execute("COMMIT;")
            except Exception as exc:
                try:
                    conn.execute("ROLLBACK;")
                except Exception:
                    pass
                raise DependencyUnavailableError(
                    message=f"Failed to initialize idempotency store: {exc}",
                    details={"db_path": str(self._db_path)},
                ) from exc
            finally:
                conn.close()

    def acquire_or_wait(
        self,
        query_id: str,
        fingerprint: str,
        wait_timeout_seconds: float = 30.0,
    ) -> tuple[Optional[BasicRagResponse], Optional[str]]:
        """
        Atomically register `query_id` across processes or wait/reuse an existing entry.
        Returns `(cached_response, owner_token)`:
        - `(BasicRagResponse, None)` when an already-completed response is reused.
        - `(None, owner_token)` when this caller owns execution.
        """
        deadline = time.monotonic() + max(0.1, wait_timeout_seconds)

        while True:
            now = time.time()
            owner_token = uuid.uuid4().hex
            lease_expires = now + self._lease_seconds

            with self._thread_lock:
                conn = self._connect()
                try:
                    conn.execute("BEGIN IMMEDIATE;")
                    conn.execute("DELETE FROM rag_idempotency WHERE expires_at <= ?", (now,))
                    row = conn.execute(
                        "SELECT fingerprint, status, response_json, expires_at "
                        "FROM rag_idempotency WHERE query_id = ?",
                        (query_id,),
                    ).fetchone()

                    if row is None:
                        conn.execute(
                            """
                            INSERT INTO rag_idempotency
                                (query_id, fingerprint, status, owner_token, response_json, created_at, expires_at)
                            VALUES (?, ?, 'IN_PROGRESS', ?, NULL, ?, ?)
                            """,
                            (query_id, fingerprint, owner_token, now, lease_expires),
                        )
                        conn.execute("COMMIT;")
                        return None, owner_token

                    stored_fp, status, resp_json, _expires_at = row
                    if str(stored_fp) != fingerprint:
                        conn.execute("ROLLBACK;")
                        raise IdempotencyConflictError(query_id)

                    if status == "COMPLETED" and resp_json:
                        conn.execute("COMMIT;")
                        return BasicRagResponse.model_validate_json(str(resp_json)), None

                    # Active IN_PROGRESS owned by another thread/process -> commit read and wait
                    conn.execute("COMMIT;")
                except IdempotencyConflictError:
                    raise
                except Exception as exc:
                    try:
                        conn.execute("ROLLBACK;")
                    except Exception:
                        pass
                    raise DependencyUnavailableError(
                        message=f"Idempotency store error during acquire: {exc}",
                    ) from exc
                finally:
                    conn.close()

            if time.monotonic() >= deadline:
                raise IdempotencyInProgressError(query_id)
            time.sleep(0.05)

    def complete(
        self,
        query_id: str,
        fingerprint: str,
        owner_token: str,
        response: BasicRagResponse,
    ) -> None:
        """Persist completed terminal response, prune expired/excess entries."""
        now = time.time()
        expires_at = now + self._ttl_seconds
        payload = response.model_dump_json()

        with self._thread_lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute("DELETE FROM rag_idempotency WHERE expires_at <= ?", (now,))
                conn.execute(
                    """
                    INSERT INTO rag_idempotency
                        (query_id, fingerprint, status, owner_token, response_json, created_at, expires_at)
                    VALUES (?, ?, 'COMPLETED', ?, ?, ?, ?)
                    ON CONFLICT(query_id) DO UPDATE SET
                        fingerprint = excluded.fingerprint,
                        status = 'COMPLETED',
                        owner_token = excluded.owner_token,
                        response_json = excluded.response_json,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at
                    WHERE rag_idempotency.owner_token = excluded.owner_token
                       OR rag_idempotency.status != 'COMPLETED'
                    """,
                    (query_id, fingerprint, owner_token, payload, now, expires_at),
                )
                count_row = conn.execute("SELECT COUNT(*) FROM rag_idempotency").fetchone()
                total = int(count_row[0]) if count_row else 0
                if total > self._max_entries:
                    excess = total - self._max_entries
                    conn.execute(
                        """
                        DELETE FROM rag_idempotency
                        WHERE query_id IN (
                            SELECT query_id FROM rag_idempotency
                            ORDER BY created_at ASC
                            LIMIT ?
                        )
                        """,
                        (excess,),
                    )
                conn.commit()
            except Exception as exc:
                try:
                    conn.execute("ROLLBACK;")
                except Exception:
                    pass
                raise DependencyUnavailableError(
                    message=f"Idempotency store error during complete: {exc}",
                ) from exc
            finally:
                conn.close()

    def abort(self, query_id: str, owner_token: str) -> None:
        """Release our IN_PROGRESS row on failure so subsequent retries can proceed."""
        with self._thread_lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                conn.execute(
                    "DELETE FROM rag_idempotency WHERE query_id = ? AND owner_token = ? AND status = 'IN_PROGRESS'",
                    (query_id, owner_token),
                )
                conn.execute("COMMIT;")
            except Exception:
                try:
                    conn.execute("ROLLBACK;")
                except Exception:
                    pass
            finally:
                conn.close()
