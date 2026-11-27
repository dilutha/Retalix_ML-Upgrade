"""MLflow experiment-tracking helpers.

Every training, bootstrap and monitoring run is tagged with the same lineage information so that any model in
the registry can be traced back to: code commit, dataset hashes, feature contract, library versions and the
threshold/calibration policy.
"""
from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import mlflow

from product_discontinuation.persistence import to_jsonable

from ..versioning import environment_versions, git_commit

MODEL_NAME = os.environ.get("MLFLOW_MODEL_NAME", "retalix-discontinuation-h13")
TRAINING_EXPERIMENT = "retalix-discontinuation-training"
MONITORING_EXPERIMENT = "retalix-monitoring"
THRESHOLD_POLICY = ("High = calibrated probability >= max-F1 threshold chosen on out-of-fold development "
                    "predictions; Medium floor leaves <= 5% of discontinued development products in Low")


def configure(tracking_uri: str | None = None) -> str:
    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        raise RuntimeError("MLFLOW_TRACKING_URI is not set")
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(os.environ.get("MLFLOW_REGISTRY_URI", uri))
    return uri


def lineage_tags(dataset_hashes: Mapping[str, str] | None = None, feature_version: str | None = None,
                 extra: Mapping[str, Any] | None = None) -> dict[str, str]:
    tags = {"git_commit": git_commit(), "feature_version": feature_version or "",
            "threshold_policy": THRESHOLD_POLICY,
            **{f"env.{k}": v for k, v in environment_versions().items()}}
    for name, sha in (dataset_hashes or {}).items():
        tags[f"dataset.{name}.sha256"] = sha
    tags.update({k: str(v) for k, v in (extra or {}).items()})
    return tags


def flatten_metrics(prefix: str, values: Mapping[str, Any]) -> dict[str, float]:
    out = {}
    for key, value in values.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and value == value:
            out[name] = float(value)
        elif isinstance(value, Mapping):
            out.update(flatten_metrics(name, value))
    return out


def log_json(data: Any, artifact_path: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / Path(artifact_path).name
        path.write_text(json.dumps(to_jsonable(data), indent=2, default=str))
        directory = str(Path(artifact_path).parent) if Path(artifact_path).parent != Path(".") else None
        mlflow.log_artifact(str(path), artifact_path=directory)


@contextmanager
def run(experiment: str, run_name: str, tags: Mapping[str, str] | None = None) -> Iterator[mlflow.ActiveRun]:
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=run_name, tags=dict(tags or {})) as active:
        yield active


def log_monitoring_run(report: dict, edition: int, run_type: str, model_version: str) -> str:
    """Record a monitoring run (drift metrics, and performance only when labels exist) in MLflow."""
    configure()
    with run(MONITORING_EXPERIMENT, f"{run_type}-edition-{edition}",
             lineage_tags(extra={"model_version": model_version, "edition": edition, "run_type": run_type,
                                 "labels_available": report["labels_available"]})) as active:
        metrics = {"prediction_psi": report["prediction_psi"],
                   "unseen_department_share": report.get("unseen_department_share", 0.0),
                   **flatten_metrics("summary", report["summary"])}
        for d in report["drift"]:
            if d["psi"] is not None and d["drift_type"] == "feature":
                metrics[f"psi.{d['feature']}"] = d["psi"]
        if report["labels_available"]:
            perf = {k: v for k, v in report["performance"].items() if k != "departments"}
            cal = {k: v for k, v in report["calibration"].items() if k != "reliability"}
            metrics.update(flatten_metrics("performance", perf))
            metrics.update(flatten_metrics("calibration", cal))
        mlflow.log_metrics(metrics)
        log_json(report, "monitoring/report.json")
        return active.info.run_id
