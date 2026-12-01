"""
app/evaluation/splitter.py

Deterministic, leakage-aware dataset splitting into:
  - development
  - validation
  - held_out_test
Groups cases by `leakage_group` so related questions sharing a provision,
legal issue, or underlying source are never split across dev/val/test.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.evaluation.dataset import EvaluationCase, EvaluationDataset

SplitName = Literal["development", "validation", "held_out_test"]


class DatasetSplitManifest(BaseModel):
    dataset_name: str
    dataset_version: str
    random_seed: int
    split_strategy: str = "grouped_by_leakage_group_deterministic_shuffle"
    development_case_ids: list[str] = Field(default_factory=list)
    validation_case_ids: list[str] = Field(default_factory=list)
    held_out_test_case_ids: list[str] = Field(default_factory=list)
    group_assignments: dict[str, SplitName] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


def build_grouped_splits(
    dataset: EvaluationDataset,
    seed: int = 20261201,
    dev_ratio: float = 0.50,
    val_ratio: float = 0.25,
) -> DatasetSplitManifest:
    """Create deterministic grouped splits preventing cross-split leakage."""
    if not (0.0 < dev_ratio < 1.0 and 0.0 < val_ratio < 1.0 and dev_ratio + val_ratio < 1.0):
        raise ValueError("Invalid split ratios")

    groups: dict[str, list[EvaluationCase]] = {}
    for case in dataset.cases:
        groups.setdefault(case.leakage_group, []).append(case)

    group_names = sorted(groups.keys())
    rng = random.Random(seed)
    rng.shuffle(group_names)

    total_cases = len(dataset.cases)
    dev_target = max(1, round(total_cases * dev_ratio))
    val_target = max(1, round(total_cases * val_ratio))

    dev_ids: list[str] = []
    val_ids: list[str] = []
    test_ids: list[str] = []
    assignments: dict[str, SplitName] = {}

    for gname in group_names:
        cids = [c.case_id for c in groups[gname]]
        if len(dev_ids) < dev_target:
            split: SplitName = "development"
            dev_ids.extend(cids)
        elif len(val_ids) < val_target:
            split = "validation"
            val_ids.extend(cids)
        else:
            split = "held_out_test"
            test_ids.extend(cids)
        assignments[gname] = split

    notes = [
        f"Grouped {total_cases} cases across {len(group_names)} leakage_group(s) with seed={seed}.",
    ]
    if total_cases < 100:
        notes.append(
            f"Sample size warning: {total_cases} total cases is below the 100-120 target; "
            "split counts are too small for statistically significant conclusions."
        )

    return DatasetSplitManifest(
        dataset_name=dataset.dataset_name,
        dataset_version=dataset.dataset_version,
        random_seed=seed,
        development_case_ids=dev_ids,
        validation_case_ids=val_ids,
        held_out_test_case_ids=test_ids,
        group_assignments=assignments,
        notes=notes,
    )


def select_split_cases(
    dataset: EvaluationDataset,
    manifest: DatasetSplitManifest,
    split_name: SplitName,
    allow_held_out_test: bool = False,
) -> list[EvaluationCase]:
    """Select cases for a split; blocks accidental held_out_test access during tuning."""
    if manifest.dataset_version != dataset.dataset_version:
        raise ValueError("Split manifest dataset_version does not match dataset")
    if split_name == "held_out_test" and not allow_held_out_test:
        raise PermissionError(
            "Held-out test set is protected during development/tuning. "
            "Pass allow_held_out_test=True only for a frozen final evaluation run."
        )

    target_ids = {
        "development": set(manifest.development_case_ids),
        "validation": set(manifest.validation_case_ids),
        "held_out_test": set(manifest.held_out_test_case_ids),
    }[split_name]

    return [c for c in dataset.cases if c.case_id in target_ids]


def save_split_manifest(manifest: DatasetSplitManifest, path: str | Path) -> None:
    Path(path).write_text(manifest.model_dump_json(indent=2), encoding="utf-8")


def load_split_manifest(path: str | Path) -> DatasetSplitManifest:
    return DatasetSplitManifest.model_validate_json(Path(path).read_text(encoding="utf-8"))
