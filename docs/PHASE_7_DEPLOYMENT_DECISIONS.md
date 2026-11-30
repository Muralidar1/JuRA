# JuRA — Phase 7 Deployment & Retry Decisions (MVP)

**Selected Deployment Model:** **`SINGLE_HOST_DEPLOYMENT`**  
**Automatic POST Retry Policy:** **`app.ai.max-retries: 0` (DISABLED)**

---

## 1. Single-Host Idempotency Policy
- JuRA MVP retains the SQLite WAL-backed `QueryIdempotencyStore` (`python-ai-engine/app/rag/idempotency.py`) using `BEGIN IMMEDIATE` transactions, SHA-256 request fingerprinting (`409 IDEMPOTENCY_CONFLICT`), lease-based stale `IN_PROGRESS` recovery, and bounded TTL/max-entry eviction.
- **Supported:** Multiple Python worker processes (`uvicorn --workers N`) on **one host** sharing the same SQLite database file and local filesystem locking environment.
- **Not Supported:** Separate hosts or separate containers with independent filesystems. Multi-host horizontal scaling will require migrating the idempotency store to a shared durable network store (such as PostgreSQL) in a future phase.
- **No extra infrastructure:** Redis or other external cache brokers are intentionally not introduced at this stage.

---

## 2. Retry Policy
- `app.ai.max-retries` remains `0` in `backend/src/main/resources/application.yml` and `PythonRagClient.java`.
- Automatic retries on `POST /rag/query` remain disabled; existing connection/response timeouts (`5000ms` / `60000ms`) and error mappings (`400`, `422`, `502`, `503`, `504`) are preserved unchanged.
