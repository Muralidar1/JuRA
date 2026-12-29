"""
scripts/sample_rag_queries.py

Manual sample legal research queries for testing the Phase 5 Basic RAG pipeline.
Prints the sample requests and can optionally execute them against a configured
local/running pipeline.
"""

from __future__ import annotations

import json

from app.models.rag_contracts import BasicRagRequest

SAMPLE_QUERIES: list[BasicRagRequest] = [
    BasicRagRequest(
        query="What is the definition of 'consumer' under the Consumer Protection Act, 2019?",
        corpus_release_id="rel-sample-2026-01",
        top_k=5,
        min_score=0.25,
    ),
    BasicRagRequest(
        query="What is the pecuniary jurisdiction of the District Commission?",
        corpus_release_id="rel-sample-2026-01",
        top_k=5,
        min_score=0.25,
    ),
    BasicRagRequest(
        query="What does Section 1 of the Bharatiya Sakshya Adhiniyam, 2023 state about short title and application?",
        corpus_release_id="rel-sample-2026-01",
        top_k=5,
        min_score=0.25,
    ),
    BasicRagRequest(
        query="What are the criminal penalties for cryptocurrency tax evasion in Mars colonies?",
        corpus_release_id="rel-sample-2026-01",
        top_k=5,
        min_score=0.25,
    ),
]


if __name__ == "__main__":
    print(json.dumps([q.model_dump() for q in SAMPLE_QUERIES], indent=2))
