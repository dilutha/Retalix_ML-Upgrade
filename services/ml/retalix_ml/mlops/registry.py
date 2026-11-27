"""MLflow Model Registry operations: register, approve, promote and roll back.

Conventions (one registered model, `MODEL_NAME`):
* version tags  model_version (platform label, e.g. 1.1.0), feature_version, validation_status
                (pending_approval | approved | rejected), gate_decision, gates_passed, approved_by, approved_at
* aliases       production          the version the API serves (MODEL_URI=models:/<name>@production)
                previous-production the version restored by `rollback`
                candidate           the latest candidate that passed every gate
Promotion requires the gate decision `eligible` and a named approver. Rollback needs no gates: it restores the
last version that was approved and served.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import mlflow
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from .tracking import MODEL_NAME, configure

PRODUCTION, PREVIOUS, CANDIDATE = "production", "previous-production", "candidate"
CACHE = Path(tempfile.gettempdir()) / "retalix-mlflow-models"


class RegistryError(RuntimeError):
    pass


def client() -> MlflowClient:
    configure()
    return MlflowClient()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _versions(c: MlflowClient):
    try:
        return c.search_model_versions(f"name = '{MODEL_NAME}'")
    except MlflowException:
        return []


def find_version(label: str, c: MlflowClient | None = None):
    c = c or client()
    matches = [v for v in _versions(c) if v.tags.get("model_version") == label]
    if not matches:
        raise RegistryError(f"no registered version has model_version={label}")
    return max(matches, key=lambda v: int(v.version))


def alias_version(alias: str, c: MlflowClient | None = None):
    c = c or client()
    try:
        return c.get_model_version_by_alias(MODEL_NAME, alias)
    except MlflowException:
        return None


def stage_of(version, aliases: set[str]) -> str:
    if PRODUCTION in aliases:
        return "production"
    status = version.tags.get("validation_status")
    if version.tags.get("archived") == "true":
        return "archived"
    return {"approved": "approved", "rejected": "rejected"}.get(status, "candidate")


def download_model_dir(version, c: MlflowClient | None = None) -> Path:
    target = CACHE / f"{MODEL_NAME}-{version.version}"
    model_dir = target / "artifacts" / "model_dir"
    if not model_dir.exists():
        shutil.rmtree(target, ignore_errors=True)
        mlflow.artifacts.download_artifacts(artifact_uri=f"models:/{MODEL_NAME}/{version.version}",
                                            dst_path=str(target))
    return model_dir


def aliases_by_version(c: MlflowClient) -> dict[str, set[str]]:
    """search_model_versions does not return aliases, so read them from the registered model."""
    try:
        registered = c.get_registered_model(MODEL_NAME)
    except MlflowException:
        return {}
    out: dict[str, set[str]] = {}
    for alias, version in (registered.aliases or {}).items():
        out.setdefault(str(version), set()).add(alias)
    return out


def list_versions() -> list[dict[str, Any]]:
    c = client()
    out = []
    alias_map = aliases_by_version(c)
    for version in sorted(_versions(c), key=lambda v: int(v.version)):
        aliases = alias_map.get(str(version.version), set())
        approval = None
        if version.tags.get("validation_status") == "approved":
            approval = {"decision": "approved", "approved_by": version.tags.get("approved_by"),
                        "approved_at": version.tags.get("approved_at"),
                        "gate_decision": version.tags.get("gate_decision")}
        run = c.get_run(version.run_id) if version.run_id else None
        out.append({"name": MODEL_NAME, "registry_version": version.version, "run_id": version.run_id,
                    "source": version.source, "model_version": version.tags.get("model_version"),
                    "stage": stage_of(version, aliases), "aliases": sorted(aliases), "approval": approval,
                    "model_dir": download_model_dir(version, c),
                    "lineage": {"git_commit": run.data.tags.get("git_commit") if run else None,
                                "training_pipeline": run.data.tags.get("run_kind") if run else None,
                                "parent_version": run.data.tags.get("compared_with") if run else None,
                                "datasets": {k: v for k, v in (run.data.tags.items() if run else [])
                                             if k.startswith("dataset.")},
                                "mlflow_experiment_id": run.info.experiment_id if run else None}})
    return out


def production_summary() -> dict[str, Any] | None:
    """Evaluation summary of the production version, logged with its training/bootstrap run."""
    version = alias_version(PRODUCTION)
    if version is None:
        return None
    path = mlflow.artifacts.download_artifacts(run_id=version.run_id, artifact_path="evaluation/summary.json")
    return json.loads(Path(path).read_text())


def gate_report(version) -> dict[str, Any]:
    path = mlflow.artifacts.download_artifacts(run_id=version.run_id, artifact_path="gates/gate_report.json")
    return json.loads(Path(path).read_text())


def register(model_info, model_version: str, feature_version: str, report: dict[str, Any],
             approved_by: str | None = None) -> str:
    """Tag a freshly logged model version with its gate outcome. Never touches the production alias."""
    c = client()
    registry_version = str(model_info.registered_model_version)
    status = "approved" if approved_by else ("pending_approval" if report["decision"] == "eligible" else "rejected")
    tags = {"model_version": model_version, "feature_version": feature_version, "validation_status": status,
            "gate_decision": report["decision"], "gates_passed": str(report["passed"]).lower()}
    if approved_by:
        tags.update(approved_by=approved_by, approved_at=_now())
    for key, value in tags.items():
        c.set_model_version_tag(MODEL_NAME, registry_version, key, value)
    if report["decision"] == "eligible" and not approved_by:
        c.set_registered_model_alias(MODEL_NAME, CANDIDATE, registry_version)
    return registry_version


def approve(label: str, approved_by: str) -> dict[str, Any]:
    c = client()
    version = find_version(label, c)
    if version.tags.get("validation_status") == "approved":
        return {"version": label, "already_approved": True}
    report = gate_report(version)
    if report["decision"] != "eligible":
        raise RegistryError(f"{label} cannot be approved: gate decision is '{report['decision']}' "
                            f"(failed: {', '.join(report['failed']) or 'none'})")
    for key, value in {"validation_status": "approved", "approved_by": approved_by, "approved_at": _now()}.items():
        c.set_model_version_tag(MODEL_NAME, version.version, key, value)
    return {"version": label, "approved_by": approved_by}


def promote(label: str, approved_by: str) -> dict[str, Any]:
    c = client()
    version = find_version(label, c)
    current = alias_version(PRODUCTION, c)
    if current is not None and current.version == version.version:
        raise RegistryError(f"{label} is already in production")
    approve(label, approved_by)
    if current is not None:
        c.set_registered_model_alias(MODEL_NAME, PREVIOUS, current.version)
        c.set_model_version_tag(MODEL_NAME, current.version, "archived", "true")
    c.set_registered_model_alias(MODEL_NAME, PRODUCTION, version.version)
    c.set_model_version_tag(MODEL_NAME, version.version, "archived", "false")
    c.set_model_version_tag(MODEL_NAME, version.version, "promoted_at", _now())
    if alias_version(CANDIDATE, c) and alias_version(CANDIDATE, c).version == version.version:
        c.delete_registered_model_alias(MODEL_NAME, CANDIDATE)
    return {"promoted_version": label, "registry_version": version.version, "approved_by": approved_by,
            "previous_version": current.tags.get("model_version") if current else None}


def rollback(reason: str) -> dict[str, Any]:
    c = client()
    current, previous = alias_version(PRODUCTION, c), alias_version(PREVIOUS, c)
    if current is None or previous is None:
        raise RegistryError("rollback needs both a production and a previous-production version")
    c.set_registered_model_alias(MODEL_NAME, PRODUCTION, previous.version)
    c.delete_registered_model_alias(MODEL_NAME, PREVIOUS)
    c.set_model_version_tag(MODEL_NAME, current.version, "archived", "true")
    c.set_model_version_tag(MODEL_NAME, current.version, "rolled_back", f"{_now()}: {reason}"[:500])
    c.set_model_version_tag(MODEL_NAME, previous.version, "archived", "false")
    return {"restored_version": previous.tags.get("model_version"),
            "rolled_back_version": current.tags.get("model_version"), "reason": reason}


def compare(label_a: str, label_b: str) -> dict[str, Any]:
    c = client()
    out = {}
    for label in (label_a, label_b):
        version = find_version(label, c)
        path = mlflow.artifacts.download_artifacts(run_id=version.run_id, artifact_path="evaluation/summary.json")
        s = json.loads(Path(path).read_text())
        out[label] = {"cv_pr_auc": s["cv"]["pr_auc"], "cv_roc_auc": s["cv"]["roc_auc"],
                      "worst_fold_pr_auc": min(f["pr_auc"] for f in s["cv"]["folds"]),
                      "test_pr_auc": s["test"]["pr_auc"], "test_roc_auc": s["test"]["roc_auc"],
                      "brier": s["calibration"]["brier"], "ece": s["calibration"]["ece"],
                      "stage": stage_of(version, aliases_by_version(c).get(str(version.version), set()))}
    return out
