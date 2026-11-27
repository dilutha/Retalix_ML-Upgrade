"""Turn a model's metadata and evaluation reports into flat evaluation records (DB rows / MLflow metrics).

Only values that exist in the artefacts are emitted. Nothing is recomputed or estimated here.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

METRIC_COLUMNS = ("n", "roc_auc", "pr_auc", "brier", "log_loss", "ece", "precision_score", "recall_score", "f1_score")


def _record(evaluation_type: str, dataset_split: str, edition: int | None = None, segment: str | None = None,
            metrics: dict[str, Any] | None = None, **values: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"evaluation_type": evaluation_type, "dataset_split": dataset_split, "edition_number": edition,
           "segment": segment, "metrics": metrics or {}}
    for column in METRIC_COLUMNS:
        value = values.get(column)
        row[column] = None if value is None or (isinstance(value, float) and value != value) else (
            int(value) if column == "n" else float(value))
    return row


def from_metadata(metadata: dict[str, Any]) -> list[dict[str, Any]]:
    records = []
    test = metadata.get("test_metrics") or {}
    calibration = metadata.get("calibration") or {}
    calibrated = calibration.get("test_calibrated") or {}
    if test:
        records.append(_record("holdout_test", "test", metadata.get("test_edition"), metrics=test, n=test.get("n"),
                               roc_auc=test.get("roc_auc"), pr_auc=test.get("pr_auc"), brier=calibrated.get("brier"),
                               log_loss=calibrated.get("log_loss"), ece=calibrated.get("ece_10_quantile_bins"),
                               precision_score=test.get("precision"), recall_score=test.get("recall"),
                               f1_score=test.get("f1")))
    for row in metadata.get("cv_summary", []):
        is_selected = row["model"] == metadata.get("model_name")
        values = dict(roc_auc=row.get("cv_roc_auc"), pr_auc=row.get("cv_pr_auc"))
        records.append(_record("model_comparison", "cv_mean", segment=row["model"], metrics=row, **values))
        if is_selected:
            records.append(_record("chronological_cv", "cv_mean", metrics=row, **values))
    for split in ("development_oof_raw", "development_oof_calibrated_in_sample", "test_raw", "test_calibrated"):
        m = calibration.get(split)
        if m:
            edition = metadata.get("test_edition") if split.startswith("test") else None
            records.append(_record("calibration", split, edition, metrics=m, n=m.get("n"), roc_auc=m.get("roc_auc"),
                                   pr_auc=m.get("pr_auc"), brier=m.get("brier"), log_loss=m.get("log_loss"),
                                   ece=m.get("ece_10_quantile_bins")))
    return records


_EDITION = re.compile(r"edition (\d+): (.+)")


def from_generalisation_table(path: Path) -> list[dict[str, Any]]:
    """Per-edition CV folds and segments from final_generalisation_h{h}.csv (written by final_validation)."""
    if not path.exists():
        return []
    records = []
    for row in pd.read_csv(path).itertuples(index=False):
        match = _EDITION.fullmatch(str(row.segment))
        values = dict(n=row.n, roc_auc=row.roc_auc, pr_auc=row.pr_auc)
        metrics = {"positive_rate": float(row.positive_rate), "source": path.name}
        if match and row.group in ("chronological CV", "held-out test"):
            edition, segment = int(match.group(1)), match.group(2)
            if segment == "all":
                if row.group == "chronological CV":
                    records.append(_record("cv_fold", "cv_oof", edition, metrics=metrics, **values))
            else:
                split = "cv_oof" if row.group == "chronological CV" else "test"
                records.append(_record("segment", split, edition, segment, metrics=metrics, **values))
    return records


def cv_fold_records(fold_metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Records from fold metrics computed by the training pipeline (edition, n, roc_auc, pr_auc, ...)."""
    return [_record("cv_fold", "cv_oof", int(f["edition"]), metrics=f, n=f.get("n"), roc_auc=f.get("roc_auc"),
                    pr_auc=f.get("pr_auc")) for f in fold_metrics]


def department_records(departments: list[dict[str, Any]], edition: int) -> list[dict[str, Any]]:
    return [_record("department", "test", edition, str(d["department"]), metrics=d, n=d["n"],
                    roc_auc=d.get("roc_auc"), pr_auc=d.get("pr_auc")) for d in departments]
