# JuRA Python AI Engine

Internal FastAPI service for document ingestion, hybrid retrieval, and evidence-grounded RAG.  
This service is internal-only and communicates with the Java Spring Boot backend.

## Setup

1. Create and activate a virtual environment (recommended):
   ```powershell
   cd python-ai-engine
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Configure environment variables:
   ```powershell
   copy .env.example .env
   ```
   Edit `.env` to set your PostgreSQL, Qdrant, embedding, and LLM configuration. Never commit `.env` or hardcode API keys.

## Running the Service

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Health & Readiness Endpoints

- `GET /health`: Returns `200 OK` when the FastAPI process is running.
- `GET /ready`: Checks connectivity to PostgreSQL and Qdrant. Returns `200 OK` when both are reachable, or `503 Service Unavailable` when any required dependency is unavailable.

## Running Tests

```powershell
python -m pytest -v
```
