"""
app/evaluation/reporter.py

Generates the structured Phase 10 Markdown Evaluation Report from ExperimentRecords.
Marks unavailable metrics honestly as NOT_MEASURED / INSUFFICIENT_DATA.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

from app.evaluation.dataset import EvaluationDataset, filter_scored_cases
from app.evaluation.splitter import DatasetSplitManifest
from app.evaluation.tracker import ExperimentRecord


def _fmt(val: Optional[float]) -> str:
    return f"{val:.4f}" if val is not None else "NOT_MEASURED"


def generate_markdown_report(
    dataset: EvaluationDataset,
    splits: Optional[DatasetSplitManifest],
    records: Sequence[ExperimentRecord],
    output_path: Optional[str | Path] = None,
) -> str:
    if not dataset.is_synthetic_fixture:
        for rec in records:
            if rec.is_synthetic_fixture or rec.baseline_status == "SYNTHETIC_SMOKE_EXECUTED":
                raise ValueError(
                    f"Refusing to include synthetic record '{rec.experiment_id}' ({rec.baseline_id}) "
                    "in a real legal evaluation report."
                )

    approved, excluded = filter_scored_cases(dataset)
    by_status: dict[str, int] = {}
    by_cat: dict[str, int] = {}
    for c in dataset.cases:
        by_status[c.review_status] = by_status.get(c.review_status, 0) + 1
        by_cat[c.category] = by_cat.get(c.category, 0) + 1

    title = (
        "# JuRA — Phase 10 Synthetic Smoke-Test Report (NOT Legal Benchmark Results)"
        if dataset.is_synthetic_fixture
        else "# JuRA — Phase 10 Reproducible Evaluation Report"
    )
    if dataset.is_synthetic_fixture:
        eval_status_line = (
            "- **Evaluation Status:** **Synthetic Smoke Test Only — Legal performance has NOT been evaluated.** "
            "Results below are from synthetic fixtures, not reviewed legal ground truth."
        )
    elif len(approved) == 0:
        eval_status_line = (
            "- **Evaluation Status:** **Legal performance has NOT YET BEEN EVALUATED** (0 `APPROVED` cases). "
            "Framework unit and synthetic smoke tests verify software behavior only and are distinct from legal benchmark results."
        )
    else:
        eval_status_line = f"- **Evaluation Status:** Evaluated on {len(approved)} genuinely `APPROVED` legal case(s)."

    lines: list[str] = [
        title,
        "",
        "## 1. Executive Summary",
        f"- **Dataset:** `{dataset.dataset_name}` (`{dataset.dataset_version}`, synthetic_fixture=`{dataset.is_synthetic_fixture}`)",
        f"- **Total Cases:** {len(dataset.cases)} | **Approved (Scored):** {0 if dataset.is_synthetic_fixture else len(approved)} | **Excluded (Unreviewed/Unresolved):** {len(excluded)}",
        eval_status_line,
        "- **Integrity Policy:** Unreviewed (`DRAFT`, `PENDING_REVIEW`, `UNRESOLVED`) cases are strictly excluded from scored metrics; `NOT_MEASURED` denotes zero valid observations (distinct from a measured score of `0.0000`).",
        "",
        "## 2. Evaluation Methodology",
        "- Isolated B0–B5 ablation configurations evaluated under identical dataset splits, corpus release, and retrieval K.",
        "- Strictly separates **measured results**, **human-reviewed judgments**, **engineering assumptions**, and **unresolved legal questions**.",
        "",
        "## 3. Dataset Composition & Review Status",
        f"- Review Status Counts: `{by_status}`",
        f"- Category Counts: `{by_cat}`",
        "",
        "## 4. Dataset Split Details",
    ]
    if splits is not None:
        lines.extend([
            f"- **Split Strategy:** `{splits.split_strategy}` (seed=`{splits.random_seed}`)",
            f"- **Development:** {len(splits.development_case_ids)} | **Validation:** {len(splits.validation_case_ids)} | **Held-Out Test:** {len(splits.held_out_test_case_ids)}",
            *[f"- Note: {n}" for n in splits.notes],
        ])
    else:
        lines.append("- No split manifest supplied.")

    lines.extend([
        "",
        "## 5. Baseline Configurations & 7. Comparison Table (B0–B5)",
        "| Baseline | Status | Executed | Scored Cases | Recall@K | Precision@K | MRR | Temporal Acc | Claim Support | Invalid Cit Rate | Unsafe Rate | Unnec Abstain |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for rec in records:
        m = rec.metrics
        lines.append(
            f"| {rec.baseline_id} | {rec.baseline_status} | {rec.executed} | {m.scored_case_count} | "
            f"{_fmt(m.recall_at_k)} | {_fmt(m.precision_at_k)} | {_fmt(m.mrr)} | "
            f"{_fmt(m.temporal_accuracy)} | {_fmt(m.claim_citation_support)} | "
            f"{_fmt(m.invalid_citation_rate)} | {_fmt(m.unsafe_answer_rate)} | {_fmt(m.unnecessary_abstention_rate)} |"
        )

    lines.extend([
        "",
        "## 6. Metric Definitions",
        "- **Recall@K:** Expected relevant evidence IDs in top-K / total expected relevant evidence IDs.",
        "- **Precision@K:** Relevant retrieved items in top-K / K (fixed denominator K).",
        "- **MRR:** Mean reciprocal rank of first relevant retrieved item (0.0 when absent).",
        "- **Temporal Accuracy:** Exact match of selected eligible provision versions vs expected versions (excluding unresolved cases).",
        "- **Claim Citation Support / Invalid Citation Rate / Evidence Coverage / Unsafe Answer Rate / Unnecessary Abstention Rate / p50 & p95 Latency:** Calculated per `app/evaluation/metrics.py`.",
        "",
        "## 8–12. Error Analysis & Latency Summary",
    ])
    for rec in records:
        m = rec.metrics
        lines.append(
            f"- **{rec.baseline_id}** ({rec.baseline_status}): "
            f"ret_p50={m.retrieval_latency_p50_ms}ms, ret_p95={m.retrieval_latency_p95_ms}ms, "
            f"e2e_p50={m.e2e_latency_p50_ms}ms, e2e_p95={m.e2e_latency_p95_ms}ms, "
            f"notes={rec.known_limitations or m.status_notes}"
        )

    lines.extend([
        "",
        "## 13. Reproducibility Instructions",
        "```bash",
        "cd python-ai-engine",
        "python scripts/run_evaluation.py --dataset evaluation/datasets/jura_eval_v1.0.json --splits evaluation/datasets/jura_eval_v1.0_splits.json --split development",
        "```",
        "",
        "## 14. Limitations & 15. Recommended Improvements",
        "- Real legal ground truth requires qualified legal reviewer sign-off (`review_status=APPROVED`) before scored runs can measure real-world accuracy.",
        "- `B0` is `NOT_REPRODUCIBLE` because raw PDFs and a fixed-size non-legal chunker (`app/ingestion/chunker.py` is empty) are absent from the repository.",
        "- `B1` evaluates semantic vector retrieval (`app/retrieval/retriever.py`) over the existing legal-aware chunked corpus (`V4__seed_consumer_protection_corpus.sql`; legal-aware chunker `app/chunking/legal_chunker.py`); it does **not** independently reproduce the original PDF ingestion/chunking process.",
        "- Statistical significance is not claimed on small sample sizes.",
    ])

    report = "\n".join(lines) + "\n"
    if output_path is not None:
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(report, encoding="utf-8")
    return report
