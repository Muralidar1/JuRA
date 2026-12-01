"""
scripts/run_evaluation.py

Reproducible Phase 10 evaluation CLI entrypoint.
Supports dataset validation, split selection (with held-out test protection),
isolated B0-B5 baseline execution, experiment record persistence, and report generation.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.evaluation.dataset import load_dataset
from app.evaluation.reporter import generate_markdown_report
from app.evaluation.runner import BASELINE_SPECS, run_baseline_experiment
from app.evaluation.splitter import load_split_manifest
from app.evaluation.tracker import save_experiment_record


def main() -> int:
    parser = argparse.ArgumentParser(description="JuRA Phase 10 Reproducible Evaluation Runner")
    parser.add_argument("--dataset", required=True, help="Path to evaluation dataset JSON")
    parser.add_argument("--splits", required=False, help="Path to split manifest JSON")
    parser.add_argument("--split", default="development", choices=["development", "validation", "held_out_test"])
    parser.add_argument("--allow-held-out-test", action="store_true", help="Explicitly unlock frozen held-out test split")
    parser.add_argument("--baselines", nargs="+", default=["B0", "B1", "B2", "B3", "B4", "B5"])
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--output-dir", default=str(ROOT / "evaluation" / "runs"))
    parser.add_argument("--report-path", default=str(ROOT.parent / "docs" / "PHASE10_EVALUATION_REPORT.md"))
    args = parser.parse_args()

    dataset = load_dataset(args.dataset)
    splits = load_split_manifest(args.splits) if args.splits else None
    repo_root = ROOT.parent

    records = []
    for bid in args.baselines:
        if bid not in BASELINE_SPECS:
            raise ValueError(f"Unknown baseline: {bid}")
        rec = run_baseline_experiment(
            repo_root=repo_root,
            baseline_id=bid,
            dataset=dataset,
            split_manifest=splits,
            split_name=args.split,
            allow_held_out_test=args.allow_held_out_test,
            k=args.k,
        )
        save_experiment_record(rec, Path(args.output_dir) / f"{rec.experiment_id}_{bid}.json")
        records.append(rec)

    generate_markdown_report(dataset, splits, records, output_path=args.report_path)
    print(f"Completed {len(records)} baseline record(s); report written to {args.report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
