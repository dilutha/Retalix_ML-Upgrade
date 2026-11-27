"""Model registry operations for the platform database (and MLflow when configured).

MLflow Model Registry is the system of record for model artefacts and aliases. `model_versions` in PostgreSQL is
the serving/audit mirror the API and UI read. Every promotion or rollback goes through MLflow first and is then
mirrored here, so both always agree.

Usage:
    python -m retalix_api.jobs.registry register-local [--stage production]   # no MLflow (local dev / CI)
    python -m retalix_api.jobs.registry sync-mlflow                           # mirror MLflow -> database
    python -m retalix_api.jobs.registry promote <version> --approved-by <email>
    python -m retalix_api.jobs.registry rollback --reason "<why>"
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, text

from product_discontinuation import config
from product_discontinuation.persistence import to_jsonable
from retalix_ml.inference import InferenceService, ModelArtifacts
from retalix_ml.mlops.evaluations import department_records, from_generalisation_table, from_metadata
from retalix_ml.mlops.monitoring import department_performance, labels_for
from retalix_ml.versioning import environment_versions, git_commit

from ..database.session import get_engine
from .common import setup

logger = logging.getLogger("retalix_api.jobs.registry")

BASELINE_APPROVAL = {
    "decision": "approved",
    "basis": "Academic validation of model 1.1.0: chronological CV, held-out edition 93, calibration provenance, "
             "SHAP local accuracy and wording audit (reports/results/final_validation_h13.json).",
    "approved_by": "baseline (pre-platform validation)",
}


def test_department_metrics(service: InferenceService, edition: int) -> list[dict[str, Any]]:
    """Per-department performance on a labelled edition, computed with the served scoring path."""
    features, preds = service.score_edition(edition)
    labels = labels_for(service.weekly, preds, edition)
    import pandas as pd

    frame = pd.DataFrame({"HierarchyLevel2": features["HierarchyLevel2"].to_numpy(),
                          "y": labels.astype(int).to_numpy(), "probability": preds["probability"].to_numpy()})
    return department_performance(frame, min_rows=50)


def upsert_model(conn: Connection, service: InferenceService, *, stage: str, approval: dict | None,
                 mlflow: dict[str, Any] | None = None, extra_metadata: dict[str, Any] | None = None,
                 results_dir: Path | None = None) -> str:
    info, metadata = service.info(), service.metadata
    calibration = metadata.get("calibration", {})
    meta = {"git_commit": git_commit(), "environment": environment_versions(),
            "calibration_fitted_on": calibration.get("fitted_on"), "threshold_method": metadata.get("threshold_method"),
            "best_params": metadata.get("best_params"), "n_train_rows": metadata.get("n_train_rows"),
            "n_test_rows": metadata.get("n_test_rows"), **(extra_metadata or {})}
    params = {
        "version": info["model_version"], "algorithm": info["algorithm"], "horizon": info["horizon"],
        "feature_version": info["feature_version"], "calibration_method": info["calibrator"]["method"],
        "calibration_version": info["model_version"], "calibration_params": json.dumps(info["calibrator"]),
        "decision_threshold": info["decision_threshold"], "medium_floor": info["medium_floor"],
        "feature_columns": json.dumps(info["feature_columns"]), "train_editions": info["train_editions"],
        "test_edition": info["test_edition"], "sklearn_version": info["sklearn_version"],
        "trained_at": info["trained_at"], "calibrated_at": info["calibrated_at"], "stage": stage,
        "approval": json.dumps(approval) if approval else None, "metadata": json.dumps(to_jsonable(meta)),
        "mlflow_model_name": (mlflow or {}).get("name"), "mlflow_model_version": (mlflow or {}).get("version"),
        "mlflow_run_id": (mlflow or {}).get("run_id"), "artifact_uri": (mlflow or {}).get("source"),
        "is_approved": stage in ("approved", "production"), "is_production": stage == "production",
    }
    if stage == "production":
        conn.execute(text("update model_versions set stage = 'archived' where stage = 'production' and version <> :v"),
                     {"v": params["version"]})
    model_id = conn.execute(text("""
        insert into model_versions (version, algorithm, horizon, feature_version, calibration_method,
          calibration_version, calibration_params, decision_threshold, medium_floor, feature_columns, train_editions,
          test_edition, sklearn_version, trained_at, calibrated_at, stage, approval, metadata, mlflow_model_name,
          mlflow_model_version, mlflow_run_id, artifact_uri, approved_at, promoted_at)
        values (:version, :algorithm, :horizon, :feature_version, :calibration_method, :calibration_version,
          cast(:calibration_params as jsonb), :decision_threshold, :medium_floor, cast(:feature_columns as jsonb),
          :train_editions, :test_edition, :sklearn_version, :trained_at, :calibrated_at, cast(:stage as model_stage),
          cast(:approval as jsonb), cast(:metadata as jsonb), :mlflow_model_name, :mlflow_model_version,
          :mlflow_run_id, :artifact_uri,
          case when :is_approved then now() end,
          case when :is_production then now() end)
        on conflict (version) do update set feature_version = excluded.feature_version, stage = excluded.stage,
          approval = coalesce(excluded.approval, model_versions.approval), metadata = excluded.metadata,
          mlflow_model_name = coalesce(excluded.mlflow_model_name, model_versions.mlflow_model_name),
          mlflow_model_version = coalesce(excluded.mlflow_model_version, model_versions.mlflow_model_version),
          mlflow_run_id = coalesce(excluded.mlflow_run_id, model_versions.mlflow_run_id),
          artifact_uri = coalesce(excluded.artifact_uri, model_versions.artifact_uri),
          approved_at = coalesce(model_versions.approved_at, excluded.approved_at),
          promoted_at = case when excluded.stage = 'production' and model_versions.stage <> 'production'
                             then now() else model_versions.promoted_at end
        returning id"""), params).scalar_one()

    records = from_metadata(metadata)
    records += from_generalisation_table((results_dir or config.RESULTS_DIR) / f"final_generalisation_h{info['horizon']}.csv")
    if info["test_edition"] in service.editions:
        records += department_records(test_department_metrics(service, info["test_edition"]), info["test_edition"])
    for record in records:
        conn.execute(text("""
            insert into model_evaluations (model_version_id, evaluation_type, dataset_split, edition_number, segment,
              n, roc_auc, pr_auc, brier, log_loss, ece, precision_score, recall_score, f1_score, metrics)
            values (:mid, :evaluation_type, :dataset_split, :edition_number, :segment, :n, :roc_auc, :pr_auc, :brier,
              :log_loss, :ece, :precision_score, :recall_score, :f1_score, cast(:metrics as jsonb))
            on conflict (model_version_id, evaluation_type, dataset_split, coalesce(edition_number, -1),
                         coalesce(segment, ''))
            do update set n = excluded.n, roc_auc = excluded.roc_auc, pr_auc = excluded.pr_auc, brier = excluded.brier,
              log_loss = excluded.log_loss, ece = excluded.ece, precision_score = excluded.precision_score,
              recall_score = excluded.recall_score, f1_score = excluded.f1_score, metrics = excluded.metrics"""),
                     {**record, "mid": model_id, "metrics": json.dumps(to_jsonable(record["metrics"]))})
    logger.info("registered model", extra={"version": info["model_version"], "stage": stage,
                                           "evaluations": len(records)})
    return str(model_id)


def set_stage(conn: Connection, version: str, stage: str, approval: dict | None = None) -> None:
    if stage == "production":
        conn.execute(text("update model_versions set stage = 'archived' where stage = 'production' and version <> :v"),
                     {"v": version})
    updated = conn.execute(text("""
        update model_versions set stage = cast(:stage as model_stage),
          approval = coalesce(cast(:approval as jsonb), approval),
          approved_at = case when :is_approved then coalesce(approved_at, now()) else approved_at end,
          promoted_at = case when :is_production then now() else promoted_at end
        where version = :v"""), {"v": version, "stage": stage, "is_approved": stage in ("approved", "production"),
                                  "is_production": stage == "production",
                                  "approval": json.dumps(approval) if approval else None}).rowcount
    if not updated:
        raise LookupError(f"model version {version} is not in the platform database; run sync-mlflow first")


def register_local(stage: str) -> str:
    service = InferenceService(ModelArtifacts.repository_default())
    with get_engine().begin() as conn:
        return upsert_model(conn, service, stage=stage, approval=BASELINE_APPROVAL if stage == "production" else None,
                            extra_metadata={"registered_from": "repository artefacts (models/, reports/)"})


def sync_mlflow() -> list[str]:
    """Mirror every registered MLflow version (tags, alias) into model_versions."""
    from retalix_ml.mlops import registry

    synced = []
    for entry in registry.list_versions():
        service = InferenceService(ModelArtifacts.from_model_dir(entry["model_dir"], config.PROCESSED_DIR))
        with get_engine().begin() as conn:
            upsert_model(conn, service, stage=entry["stage"], approval=entry.get("approval"),
                         mlflow={"name": entry["name"], "version": entry["registry_version"],
                                 "run_id": entry["run_id"], "source": entry["source"]},
                         extra_metadata=entry.get("lineage"))
        synced.append(f"{entry['model_version']} ({entry['stage']})")
    return synced


def main(argv=None) -> None:
    parser = setup("Model registry operations.")
    sub = parser.add_subparsers(dest="command", required=True)
    local = sub.add_parser("register-local", help="register the repository model in the database")
    local.add_argument("--stage", default="production", choices=["candidate", "approved", "production"])
    sub.add_parser("sync-mlflow", help="mirror the MLflow registry into the database")
    promote = sub.add_parser("promote", help="promote an approved version to production (MLflow alias + database)")
    promote.add_argument("version")
    promote.add_argument("--approved-by", required=True)
    rollback = sub.add_parser("rollback", help="move production back to the previous production version")
    rollback.add_argument("--reason", required=True)
    args = parser.parse_args(argv)

    if args.command == "register-local":
        print(json.dumps({"model_version_id": register_local(args.stage)}))
    elif args.command == "sync-mlflow":
        print(json.dumps({"synced": sync_mlflow()}))
    elif args.command == "promote":
        from retalix_ml.mlops import registry

        result = registry.promote(args.version, approved_by=args.approved_by)
        with get_engine().begin() as conn:
            set_stage(conn, args.version, "production", {**result, "promoted_at": datetime.now(timezone.utc).isoformat()})
            if result.get("previous_version"):
                set_stage(conn, result["previous_version"], "archived")
        print(json.dumps(result))
    elif args.command == "rollback":
        from retalix_ml.mlops import registry

        result = registry.rollback(reason=args.reason)
        with get_engine().begin() as conn:
            set_stage(conn, result["restored_version"], "production",
                      {"rollback": True, "reason": args.reason, "from_version": result["rolled_back_version"]})
            set_stage(conn, result["rolled_back_version"], "archived")
        print(json.dumps(result))


if __name__ == "__main__":
    main()
