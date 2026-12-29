# JuRA Phase 6 — Java–Python Internal API Contract

## 1. Responsibility Separation
- **Java Spring Boot (Authoritative Orchestrator):** Owns authentication, user identity, query history (`legal_queries`), query lifecycle (`PENDING → PROCESSING → terminal`), corpus release selection (`PUBLISHED` only), and legal temporal/applicability decisions (`eligible_provision_version_ids`).
- **Python FastAPI (AI / Retrieval Engine):** Owns query embedding, Qdrant vector retrieval & ranking, Java-backed chunk hydration, prompt/context preparation, LLM generation, and backend `evidence_id` validation. Python **must not** override Java's `corpus_release_id` or `eligible_provision_version_ids`.
- **Frontend (React):** Communicates exclusively with Java (`/api/queries`, `/api/chat`, etc.).

---

## 2. Outbound RAG Request (`Java → Python`: `POST /rag/query`)

### Headers
- `Content-Type: application/json`
- `Accept: application/json`
- `X-Correlation-ID: <uuid>` (generated/propagated by Java `PythonRagClient`, echoed by Python)

### JSON Payload (`BasicRagRequest` / `RagQueryRequest`)
```json
{
  "query_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "query": "What is the pecuniary jurisdiction of the District Commission?",
  "corpus_release_id": "77777777-7777-4777-8777-777777777001",
  "eligible_provision_version_ids": [
    "55555555-5555-4555-8555-555555555001"
  ],
  "top_k": 5,
  "min_score": 0.25,
  "filters": {
    "document_type": "ACT",
    "legal_status": "IN_FORCE"
  }
}
```
- `eligible_provision_version_ids`:
  - When non-empty, Python filters Qdrant by `provision_version_id` (`MatchAny`) and verifies hydrated chunks against this allowlist.
  - When explicitly `[]`, Python abstains immediately with `INSUFFICIENT_EVIDENCE` without querying Qdrant or the LLM.

---

## 3. Inbound RAG Response (`Python → Java`)

### JSON Payload (`BasicRagResponse` / `RagResponseDto`)
```json
{
  "query_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "query": "What is the pecuniary jurisdiction of the District Commission?",
  "status": "ANSWERED",
  "answer_summary": "...",
  "disclaimer": "...",
  "claims": [
    {
      "statement": "...",
      "evidence_ids": ["chunk-1"],
      "unverified_evidence_ids": []
    }
  ],
  "uncertainty": {
    "insufficient_evidence": false,
    "missing_information": [],
    "rejected_evidence_ids": [],
    "notes": []
  },
  "retrieval_metadata": {
    "top_k": 5,
    "min_score": 0.25,
    "retrieved_count": 1,
    "filtered_count": 1,
    "context_chunk_ids": ["chunk-1"],
    "excluded_for_budget_ids": [],
    "unhydrated_chunk_ids": [],
    "estimated_context_tokens": 120,
    "context_overflow": false,
    "provider": "gemini",
    "model_name": "gemini-2.0-flash",
    "corpus_release_id": "77777777-7777-4777-8777-777777777001"
  },
  "evidence": [
    {
      "chunk_id": "chunk-1",
      "point_id": "pt-1",
      "score": 0.91,
      "instrument_id": "...",
      "provision_id": "...",
      "provision_version_id": "55555555-5555-4555-8555-555555555001",
      "document_id": "...",
      "corpus_release_id": "77777777-7777-4777-8777-777777777001",
      "section_number": "Section 34",
      "heading": "Jurisdiction of District Commission",
      "page_start": 12,
      "page_end": 12,
      "legal_status": "IN_FORCE",
      "text": "...",
      "text_resolved": true
    }
  ],
  "error_code": null,
  "error_message": null
}
```

### Supported Terminal Generation Statuses
- `ANSWERED`, `PARTIAL_EVIDENCE` (mapped to `QueryStatus.PARTIAL`), `NEEDS_FACTS`, `CONFLICT`, `INSUFFICIENT_EVIDENCE`, `OUT_OF_SCOPE`, `ANSWER_WITHHELD`, `FAILED`.

---

## 4. Internal Chunk Hydration & Registration (`Python → Java`)
- `POST /api/internal/chunks/hydrate` (header `X-Internal-Token`)
- `POST /api/internal/chunks/register` (header `X-Internal-Token`)

---

## 5. Error Mapping & Controlled Retry Policy
- **Retries (`PythonRagClient`):** Automatic retries on `POST /rag/query` are **disabled by default** (`app.ai.max-retries: 0`) until `query_id` idempotency is implemented on Python, preventing duplicate LLM generation on ambiguous `503`/connection-reset failures.
- **Status mapping:** `400 → 400`, `422 → 422`, `503 / connection refused → 503`, `504 / SocketTimeoutException → 504`, `FAILED / malformed JSON / unauthorized evidence → 502`.
