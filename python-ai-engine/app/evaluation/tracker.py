"""
app/evaluation/tracker.py

Machine-readable experiment tracking with git provenance, hardware/environment
details, and automatic secret scrubbing so tokens/keys/passwords are never persisted.
"""

from __future__ import annotations

import platform
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.evaluation.error_analysis import ErrorAnalysisReport
from app.evaluation.metrics import MetricSummary

_SECRET_KEY_RE = re.compile(r"(key|token|secret|password|passwd|auth)", re.IGNORECASE)
_URL_CRED_RE = re.compile(r"(://[^:\s/]+:)[^@\s]+(@)")


def scrub_secrets(obj: Any) -> Any:
    """Recursively mask any sensitive keys or URL credentials before persistence."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if _SECRET_KEY_RE.search(str(k)):
                cleaned[k] = "***REDACTED***"
            else:
                cleaned[k] = scrub_secrets(v)
        return cleaned
    if isinstance(obj, list):
        return [scrub_secrets(x) for x in obj]
    if isinstance(obj, str):
        return _URL_CRED_RE.sub(r"\1***REDACTED***\2", obj)
    return obj


def _git_info(repo_root: Path) -> tuple[str, str]:
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        status = subprocess.check_output(
            ["git", "-C", str(repo_root), "status", "--short"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return commit or "unknown", "dirty" if status else "clean"
    except Exception:
        return "unknown", "unknown"


class ExperimentRecord(BaseModel):
    experiment_id: str = Field(default_factory=lambda: f"exp-{uuid.uuid4().hex[:12]}")
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    git_commit_hash: str
    working_tree_status: str
    baseline_id: str
    baseline_status: str = "NOT_RUN"  # "SCORED" | "SYNTHETIC_SMOKE_EXECUTED" | "EXECUTED_NO_SCORED_CASES" | "NOT_RUN" | "NOT_REPRODUCIBLE"
    implemented: bool = True
    executed: bool = False
    scored: bool = False
    approved_case_count: int = 0
    executed_case_count: int = 0
    excluded_case_count: int = 0
    dataset_name: str
    dataset_version: str
    dataset_split: str
    is_synthetic_fixture: bool = False
    corpus_release_id: str
    embedding_model: str
    embedding_revision: Optional[str] = None
    retrieval_config: dict[str, Any] = Field(default_factory=dict)
    temporal_filtering_enabled: bool
    validation_enabled: bool
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    environment: dict[str, Any] = Field(default_factory=dict)
    metrics: MetricSummary
    error_analysis: Optional[ErrorAnalysisReport] = None
    excluded_cases: list[dict[str, str]] = Field(default_factory=list)
    known_limitations: list[str] = Field(default_factory=list)


def build_experiment_record(
    repo_root: Path,
    baseline_id: str,
    baseline_status: str,
    dataset_name: str,
    dataset_version: str,
    dataset_split: str,
    is_synthetic_fixture: bool,
    corpus_release_id: str,
    embedding_model: str,
    embedding_revision: Optional[str],
    retrieval_config: dict[str, Any],
    temporal_filtering_enabled: bool,
    validation_enabled: bool,
    llm_provider: Optional[str],
    llm_model: Optional[str],
    metrics: MetricSummary,
    error_analysis: Optional[ErrorAnalysisReport],
    excluded_cases: list[dict[str, str]],
    known_limitations: list[str],
    implemented: bool = True,
    executed: bool = False,
    scored: bool = False,
    approved_case_count: int = 0,
    executed_case_count: int = 0,
    excluded_case_count: Optional[int] = None,
) -> ExperimentRecord:
    commit, tree_status = _git_info(repo_root)
    env_info = {
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "machine": platform.machine(),
    }
    return ExperimentRecord(
        git_commit_hash=commit,
        working_tree_status=tree_status,
        baseline_id=baseline_id,
        baseline_status=baseline_status,
        implemented=implemented,
        executed=executed,
        scored=scored,
        approved_case_count=approved_case_count,
        executed_case_count=executed_case_count,
        excluded_case_count=len(excluded_cases) if excluded_case_count is None else excluded_case_count,
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        dataset_split=dataset_split,
        is_synthetic_fixture=is_synthetic_fixture,
        corpus_release_id=corpus_release_id,
        embedding_model=embedding_model,
        embedding_revision=embedding_revision,
        retrieval_config=scrub_secrets(retrieval_config),
        temporal_filtering_enabled=temporal_filtering_enabled,
        validation_enabled=validation_enabled,
        llm_provider=llm_provider,
        llm_model=llm_model,
        environment=env_info,
        metrics=metrics,
        error_analysis=error_analysis,
        excluded_cases=excluded_cases,
        known_limitations=known_limitations,
    )


def save_experiment_record(record: ExperimentRecord, output_path: str | Path) -> None:
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(record.model_dump_json(indent=2), encoding="utf-8")
