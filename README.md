# JuRA — Juristic Retrieval-Augmented Intelligence

> **Evidence-Grounded, Temporal-Aware Legal Research System (Backend & AI Engine)**

JuRA is a multi-service legal research backend combining a **Java Spring Boot** orchestration/authority service with a **Python FastAPI** hybrid RAG engine, **PostgreSQL** (with Flyway migrations and full-text search), and **Qdrant** vector search.

> **Current Scope:** Phases 1–10 and Phase 11A (security, Docker Compose, observability, CI, and frontend handoff documentation) are complete. The React frontend is deferred to Phase 11B.

---

## Architecture & Service Responsibilities

- **Spring Boot Backend (`backend/`, Port `8080`)**:
  - Client-facing REST API, stateless JWT authentication (`BCrypt` + HMAC-SHA JWT with optional issuer/audience validation), user ownership enforcement, single-host rate limiting, and explicit CORS.
  - Authoritative legal corpus, Flyway schema migrations (`V1`–`V11`), deterministic temporal applicability engine, grounding/citation/quotation validation, and PostgreSQL query/audit persistence.
- **Python FastAPI AI Engine (`python-ai-engine/`, Port `8000`)**:
  - Internal RAG service (`POST /rag/query` protected by `X-Internal-Token`), Qdrant semantic search, hybrid RRF fusion (`semantic` + PostgreSQL FTS + exact legal identifier matching + 1-hop relation expansion), prompt-injection boundary wrapping, and claim/quote validation.
- **PostgreSQL (`5432`)**: Authoritative legal corpus, temporal rules, users, queries, retrieval traces, and validation records.
- **Qdrant (`6333` / `6334`)**: Vector index for legal chunk embeddings.

---

## Prerequisites & Environment Setup

- **Docker Desktop** (for Compose local demonstration) OR:
  - **Java 21 JDK** & **Maven 3.9+**
  - **Python 3.12+**
  - **PostgreSQL 14+** & **Qdrant**

Copy `.env.example` to `.env` before starting Docker Compose:
```bash
cp .env.example .env
```
> **Never commit `.env` or real API keys/secrets.** Production profiles (`SPRING_PROFILES_ACTIVE=prod` / `ENVIRONMENT=production`) fail fast at startup if `JWT_SECRET`, `INTERNAL_API_TOKEN`, or `DATABASE_PASSWORD` use missing or default values.

---

## Docker Compose (Local Demonstration)

Start PostgreSQL, Qdrant, Python AI Engine, and Spring Boot Backend (Flyway migrations run automatically on backend startup):
```bash
docker compose up -d --build
```
Check service status and health:
```bash
docker compose ps
curl http://localhost:8080/api/health
curl http://localhost:8080/api/ready
curl http://localhost:8000/health
curl http://localhost:8000/ready
```
Shut down (preserving persistent `jura_pg_data` and `jura_qdrant_data` volumes):
```bash
docker compose down
```
To include the Phase 11B React placeholder container:
```bash
docker compose --profile frontend up -d
```

---

## Test Commands

- **Java Spring Boot Tests (111 tests):**
  ```bash
  mvn -f backend/pom.xml test
  ```
- **Python AI Engine Offline Tests (no live LLM calls):**
  ```bash
  cd python-ai-engine
  python -m pytest tests
  ```
- **Docker Compose & Whitespace Validation:**
  ```bash
  docker compose config -q
  git diff --check
  ```

---

## Health, Observability & Security

- **Liveness:** `GET /api/health` (Java) and `GET /health` (Python) report process availability without exposing secrets.
- **Readiness:** `GET /api/ready` (Java, checks PostgreSQL + Python `/ready`) and `GET /ready` (Python, checks PostgreSQL + Qdrant) return `503 Service Unavailable` when dependencies are unreachable.
- **Correlation IDs & Latency:** `CorrelationIdFilter` propagates `X-Correlation-ID` across Java and Python and logs request duration (`elapsedMs`).
- **Rate Limiting:** `RateLimitFilter` enforces configurable per-minute limits on `/api/auth/**` and `POST /api/queries`.
- **Internal Auth:** `/api/internal/chunks/**` (Java) and `/rag/query` (Python) validate `X-Internal-Token` in constant time and fail closed outside `dev`/`test` profiles.

---

## API & Frontend Handoff Documentation

- Swagger UI (local dev): `http://localhost:8080/swagger-ui.html`
- Frontend API Contracts: [docs/FRONTEND_API_INTEGRATION.md](docs/FRONTEND_API_INTEGRATION.md)
- Frontend Feature Inventory & Gaps: [docs/FRONTEND_FEATURE_INVENTORY.md](docs/FRONTEND_FEATURE_INVENTORY.md)
- Phase 10 Evaluation Report: [docs/PHASE10_EVALUATION_REPORT.md](docs/PHASE10_EVALUATION_REPORT.md)

---

## Legal Corpus Scope & Known Limitations

- Seeded corpus (`V4__seed_consumer_protection_corpus.sql`) covers the **Consumer Protection Act, 1986**, **Consumer Protection Act, 2019**, **Consumer Protection (Jurisdiction of the District Commission, the State Commission and the National Commission) Rules, 2021**, and **Neena Aneja v. Jai Prakash Associates Ltd. (2021)**.
- Phase 10 legal benchmark accuracy is `NOT_MEASURED` until qualified legal reviewers approve (`review_status=APPROVED`) cases in `python-ai-engine/evaluation/datasets/jura_eval_v1.0.json`.
- Rate limiting is in-memory single-host only; horizontal scaling requires externalized rate-limit storage.

---

## Troubleshooting

- **Backend `/api/ready` returns `503`:** Check `docker compose logs postgres python-ai-engine` to verify PostgreSQL migrations completed and Qdrant is reachable.
- **Startup fails with secret validation error:** Ensure `JWT_SECRET`, `INTERNAL_API_TOKEN`, and `DATABASE_PASSWORD` are set when running with `prod`/`production` profiles.
- **`429 Too Many Requests` during local testing:** Increase `RATE_LIMIT_AUTH_PER_MIN` / `RATE_LIMIT_QUERY_PER_MIN` or set `RATE_LIMIT_ENABLED=false` in `.env` for local load tests.
