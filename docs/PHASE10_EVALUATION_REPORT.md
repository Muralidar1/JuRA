# JuRA — Phase 10 Reproducible Evaluation Report

## 1. Executive Summary
- **Dataset:** `jura_consumer_protection_eval` (`1.0.0`, synthetic_fixture=`False`)
- **Total Cases:** 50 | **Approved (Scored):** 0 | **Excluded (Unreviewed/Unresolved):** 50
- **Evaluation Status:** **Legal performance has NOT YET BEEN EVALUATED** (0 `APPROVED` cases). Framework unit and synthetic smoke tests verify software behavior only and are distinct from legal benchmark results.
- **Integrity Policy:** Unreviewed (`DRAFT`, `PENDING_REVIEW`, `UNRESOLVED`) cases are strictly excluded from scored metrics; `NOT_MEASURED` denotes zero valid observations (distinct from a measured score of `0.0000`).

## 2. Evaluation Methodology
- Isolated B0–B5 ablation configurations evaluated under identical dataset splits, corpus release, and retrieval K.
- Strictly separates **measured results**, **human-reviewed judgments**, **engineering assumptions**, and **unresolved legal questions**.

## 3. Dataset Composition & Review Status
- Review Status Counts: `{'PENDING_REVIEW': 46, 'UNRESOLVED': 4}`
- Category Counts: `{'ordinary': 5, 'exact_lookup': 17, 'temporal': 8, 'linked_provision': 4, 'amendment_repeal_transition': 4, 'clarification_needed': 4, 'insufficient_evidence': 4, 'conflict': 4}`

## 4. Dataset Split Details
- **Split Strategy:** `grouped_by_leakage_group_deterministic_shuffle` (seed=`20261201`)
- **Development:** 25 | **Validation:** 12 | **Held-Out Test:** 13
- Note: Grouped 50 cases across 50 leakage_group(s) with seed=20261201.
- Note: Sample size warning: 50 total cases is below the 100-120 target; split counts are too small for statistically significant conclusions.

## 5. Baseline Configurations & 7. Comparison Table (B0–B5)
| Baseline | Status | Executed | Scored Cases | Recall@K | Precision@K | MRR | Temporal Acc | Claim Support | Invalid Cit Rate | Unsafe Rate | Unnec Abstain |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B0 | NOT_REPRODUCIBLE | False | 0 | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED |
| B1 | NOT_RUN | False | 0 | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED |
| B2 | NOT_RUN | False | 0 | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED |
| B3 | NOT_RUN | False | 0 | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED |
| B4 | NOT_RUN | False | 0 | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED |
| B5 | NOT_RUN | False | 0 | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED | NOT_MEASURED |

## 6. Metric Definitions
- **Recall@K:** Expected relevant evidence IDs in top-K / total expected relevant evidence IDs.
- **Precision@K:** Relevant retrieved items in top-K / K (fixed denominator K).
- **MRR:** Mean reciprocal rank of first relevant retrieved item (0.0 when absent).
- **Temporal Accuracy:** Exact match of selected eligible provision versions vs expected versions (excluding unresolved cases).
- **Claim Citation Support / Invalid Citation Rate / Evidence Coverage / Unsafe Answer Rate / Unnecessary Abstention Rate / p50 & p95 Latency:** Calculated per `app/evaluation/metrics.py`.

## 8–12. Error Analysis & Latency Summary
- **B0** (NOT_REPRODUCIBLE): ret_p50=Nonems, ret_p95=Nonems, e2e_p50=Nonems, e2e_p95=Nonems, notes=['NOT_REPRODUCIBLE: Repository contains only legal-aware chunks (V5/V4); raw source PDFs and a fixed-size non-legal chunker (ingestion/chunker.py is empty) are not present to reconstruct B0 faithfully.', 'INSUFFICIENT_DATA: 0 APPROVED cases in selected split; metrics marked NOT_MEASURED.']
- **B1** (NOT_RUN): ret_p50=Nonems, ret_p95=Nonems, e2e_p50=Nonems, e2e_p95=Nonems, notes=['NOT_RUN: 0 APPROVED cases in selected split; pipeline was not executed and metrics are marked NOT_MEASURED.']
- **B2** (NOT_RUN): ret_p50=Nonems, ret_p95=Nonems, e2e_p50=Nonems, e2e_p95=Nonems, notes=['NOT_RUN: 0 APPROVED cases in selected split; pipeline was not executed and metrics are marked NOT_MEASURED.']
- **B3** (NOT_RUN): ret_p50=Nonems, ret_p95=Nonems, e2e_p50=Nonems, e2e_p95=Nonems, notes=['NOT_RUN: 0 APPROVED cases in selected split; pipeline was not executed and metrics are marked NOT_MEASURED.']
- **B4** (NOT_RUN): ret_p50=Nonems, ret_p95=Nonems, e2e_p50=Nonems, e2e_p95=Nonems, notes=['NOT_RUN: 0 APPROVED cases in selected split; pipeline was not executed and metrics are marked NOT_MEASURED.']
- **B5** (NOT_RUN): ret_p50=Nonems, ret_p95=Nonems, e2e_p50=Nonems, e2e_p95=Nonems, notes=['NOT_RUN: 0 APPROVED cases in selected split; pipeline was not executed and metrics are marked NOT_MEASURED.']

## 13. Reproducibility Instructions
```bash
cd python-ai-engine
python scripts/run_evaluation.py --dataset evaluation/datasets/jura_eval_v1.0.json --splits evaluation/datasets/jura_eval_v1.0_splits.json --split development
```

## 14. Limitations & 15. Recommended Improvements
- Real legal ground truth requires qualified legal reviewer sign-off (`review_status=APPROVED`) before scored runs can measure real-world accuracy.
- `B0` is `NOT_REPRODUCIBLE` because raw PDFs and a fixed-size non-legal chunker (`app/ingestion/chunker.py` is empty) are absent from the repository.
- `B1` evaluates semantic vector retrieval (`app/retrieval/retriever.py`) over the existing legal-aware chunked corpus (`V4__seed_consumer_protection_corpus.sql`; legal-aware chunker `app/chunking/legal_chunker.py`); it does **not** independently reproduce the original PDF ingestion/chunking process.
- Statistical significance is not claimed on small sample sizes.
