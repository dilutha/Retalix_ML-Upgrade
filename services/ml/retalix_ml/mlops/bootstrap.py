"""Import the validated model 1.1.0 into MLflow as the production reference, without retraining it.

The run records the model's real evaluation evidence (from reports/ and models/metadata/), recomputes only the
operational checks (parity, SHAP additivity, latency) with the current runtime, registers the bundle as an MLflow
pyfunc model and points the `production` alias at it. Idempotent: re-running does nothing if 1.1.0 exists.

Usage: MLFLOW_TRACKING_URI=... python -m retalix_ml.mlops.bootstrap
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import mlflow
import pandas as pd

from product_discontinuation import config
from product_discontinuation.persistence import to_jsonable

from ..inference import InferenceService, ModelArtifacts
from ..versioning import file_sha256
from . import gates, registry, tracking
from .evaluations import from_generalisation_table
from .monitoring import department_performance, labels_for
from .pyfunc import RetalixDiscontinuationModel
from .summary import build_summary, operational_checks

BASELINE_APPROVER = "baseline (pre-platform academic validation)"


def baseline_fold_metrics(horizon: int) -> list[dict]:
    rows = from_generalisation_table(config.RESULTS_DIR / f"final_generalisation_h{horizon}.csv")
    folds = [{"edition": r["edition_number"], "n": r["n"], "roc_auc": r["roc_auc"], "pr_auc": r["pr_auc"]}
             for r in rows if r["evaluation_type"] == "cv_fold"]
    if len(folds) != len(config.CV_TEST_EDITIONS):
        raise RuntimeError("baseline CV fold results not found in final_generalisation table")
    return folds


def stage_model_dir(target: Path, horizon: int) -> Path:
    (target / "models").mkdir(parents=True)
    (target / "metadata").mkdir()
    for name in (f"discontinuation_model_h{horizon}.joblib", f"shap_background_h{horizon}.parquet"):
        shutil.copy2(config.MODELS_DIR / name, target / "models" / name)
    for name in (f"discontinuation_model_h{horizon}.json", f"shap_background_h{horizon}.json"):
        shutil.copy2(config.METADATA_DIR / name, target / "metadata" / name)
    return target


def run() -> dict:
    tracking.configure()
    try:
        existing = registry.find_version(config.MODEL_VERSION)
        return {"status": "exists", "registry_version": existing.version}
    except registry.RegistryError:
        pass

    service = InferenceService(ModelArtifacts.repository_default())
    horizon, test_edition = service.horizon, service.metadata["test_edition"]
    features, preds = service.score_edition(test_edition)
    labels = labels_for(service.weekly, preds, test_edition)
    departments = department_performance(pd.DataFrame({
        "HierarchyLevel2": features["HierarchyLevel2"].to_numpy(), "y": labels.astype(int).to_numpy(),
        "probability": preds["probability"].to_numpy()}), min_rows=50)
    validation = json.loads((config.RESULTS_DIR / "data_validation.json").read_text())
    data_quality = {"incomplete_editions": validation.get("incomplete_editions", []),
                    "censored_editions": list(config.CENSORED_EDITIONS)}
    operational = operational_checks(service, features)
    summary = build_summary(service, test_features=features, test_labels=labels,
                            fold_metrics=baseline_fold_metrics(horizon), departments=departments,
                            data_quality=data_quality, sample_frac=1.0, operational=operational)
    report = gates.evaluate(summary, production=None)
    if not report["passed"]:
        raise RuntimeError(f"baseline failed its own gates: {report['failed']}")

    datasets = {p.stem: file_sha256(p) for p in (config.CATALOGUE_PATH, config.PRODUCT_DETAILS_PATH) if p.exists()}
    tags = tracking.lineage_tags(datasets, service.feature_version,
                                 {"run_kind": "baseline_import", "model_version": service.model_version})
    with tracking.run(tracking.TRAINING_EXPERIMENT, f"baseline-{service.model_version}", tags) as active:
        meta = service.metadata
        mlflow.log_params({"algorithm": meta["model_name"], "horizon": horizon, "train_editions": meta["train_editions"],
                           "test_edition": test_edition, "n_train_rows": meta["n_train_rows"],
                           "decision_threshold": service.bundle["threshold"],
                           "medium_floor": service.bundle["risk_medium_floor"],
                           "calibration": "platt", "calibrator_a": service.bundle["calibrator"]["a"],
                           "calibrator_b": service.bundle["calibrator"]["b"],
                           **{f"param.{k}": v for k, v in meta["best_params"].items()}})
        mlflow.log_metrics({**tracking.flatten_metrics("cv", {k: v for k, v in summary["cv"].items() if k != "folds"}),
                            **{f"cv.fold_{f['edition']}.{m}": f[m] for f in summary["cv"]["folds"]
                               for m in ("roc_auc", "pr_auc")},
                            **tracking.flatten_metrics("test", summary["test"]),
                            **tracking.flatten_metrics("calibration", summary["calibration"]),
                            **tracking.flatten_metrics("operational", operational)})
        tracking.log_json(summary, "evaluation/summary.json")
        tracking.log_json(report, "gates/gate_report.json")
        mlflow.log_artifacts(str(config.FIGURES_DIR), "reports/figures")
        mlflow.log_artifacts(str(config.RESULTS_DIR), "reports/results")
        mlflow.log_artifacts(str(config.METADATA_DIR), "model_metadata")
        with tempfile.TemporaryDirectory() as tmp:
            model_dir = stage_model_dir(Path(tmp) / "model_dir", horizon)
            info = mlflow.pyfunc.log_model(
                name="model", python_model=RetalixDiscontinuationModel(),
                artifacts={"model_dir": str(model_dir)}, input_example=features[service.columns].head(5),
                registered_model_name=tracking.MODEL_NAME)
        version = registry.register(info, service.model_version, service.feature_version, report,
                                    approved_by=BASELINE_APPROVER)
        registry.client().set_registered_model_alias(tracking.MODEL_NAME, registry.PRODUCTION, version)
        return {"status": "registered", "run_id": active.info.run_id, "registry_version": version,
                "summary": {"cv": {k: summary["cv"][k] for k in ("roc_auc", "pr_auc")}, "test": summary["test"],
                            "calibration": summary["calibration"], "operational": operational}}


def main(argv=None) -> None:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    print(json.dumps(to_jsonable(run()), indent=2))


if __name__ == "__main__":
    main()
