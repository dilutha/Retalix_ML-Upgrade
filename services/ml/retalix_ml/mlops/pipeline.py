"""Reproducible training pipeline with MLflow tracking, promotion gates and registry hand-off.

Stages (each reuses the validated product_discontinuation code):
  1. load        data.load_catalogue / load_product_details, dataset SHA-256 hashes
  2. validate    train.validate_and_report (schema, integrity, censored editions)
  3. features    features.build_features; train.modelling_sets; explicit leakage guards
  4. train       train.train_primary (tuning with expanding-window CV, model selection, max-F1 threshold,
                 held-out evaluation, Platt calibration, SHAP background, bundle)
  5. chronology  out-of-fold metrics per CV edition for the selected configuration
  6. calibrate   (inside step 4) calibration metrics on the held-out edition
  7. shap        SHAP local-accuracy and TreeSHAP cross-check on held-out rows; parity; latency
  8. compare     promotion gates against the production model's evaluation summary
  9. register    log the model to MLflow, register a version tagged with the gate decision

The production alias is never moved here. Promotion is a separate, human-approved step (registry.promote).

Usage:
  MLFLOW_TRACKING_URI=... python -m retalix_ml.mlops.pipeline                      # full run
  MLFLOW_TRACKING_URI=... python -m retalix_ml.mlops.pipeline --sample-frac 0.1 --n-iter 2   # dev run
"""
from __future__ import annotations

import argparse
import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import mlflow
import numpy as np

from product_discontinuation import config, train
from product_discontinuation.data import load_catalogue, load_product_details, merge_product_details
from product_discontinuation.evaluation import classification_metrics
from product_discontinuation.features import STATUS_FEATURES, all_feature_columns, build_features, edition_history
from product_discontinuation.modelling import MODEL_NAMES, make_pipeline, out_of_fold_predictions
from product_discontinuation.persistence import model_paths, to_jsonable

from ..inference import InferenceService, ModelArtifacts
from ..versioning import file_sha256
from . import gates, registry, tracking
from .monitoring import department_performance
from .pyfunc import RetalixDiscontinuationModel
from .summary import build_summary, operational_checks


class LeakageError(AssertionError):
    pass


def log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def assert_no_leakage(history, dev, test, horizon: int) -> None:
    """Hard guards, independent of the training code's own checks."""
    censored = set(config.CENSORED_EDITIONS)
    if censored & set(dev["CatEdition"]) or censored & set(test["CatEdition"]):
        raise LeakageError("a censored (unlabelled) edition reached the training or test set")
    if dev["CatEdition"].max() >= test["CatEdition"].min():
        raise LeakageError("training editions are not strictly earlier than the test edition")
    if set(all_feature_columns(horizon)) & set(STATUS_FEATURES):
        raise LeakageError("Status-derived features are in the model inputs")
    if history.loc[history["CatEdition"].isin(censored), config.TARGET].notna().any():
        raise LeakageError("the history table carries outcomes for a censored edition")


def fold_metrics(selected: str, params: dict, dev, horizon: int) -> list[dict]:
    columns = all_feature_columns(horizon)
    oof = out_of_fold_predictions(make_pipeline(selected, horizon, params=params), dev[columns],
                                  dev[config.TARGET], dev["CatEdition"])
    editions = dev.loc[oof.index, "CatEdition"]
    out = []
    for edition in config.CV_TEST_EDITIONS:
        mask = editions == edition
        m = classification_metrics(dev.loc[oof.index[mask], config.TARGET], oof[mask])
        out.append({"edition": int(edition), "n": int(mask.sum()), "roc_auc": float(m["roc_auc"]),
                    "pr_auc": float(m["pr_auc"]), "positive_rate": float(m["positive_rate"])})
    return out


def relabel_bundle(dirs: train.OutputDirs, horizon: int, version: str) -> None:
    """Give the candidate its own version label (train_primary writes config.MODEL_VERSION)."""
    model_path, meta_path = model_paths(horizon, dirs.models, dirs.metadata)
    bundle = joblib.load(model_path)
    bundle["model_version"] = version
    joblib.dump(bundle, model_path, compress=3)
    metadata = json.loads(meta_path.read_text())
    metadata["model_version"] = version
    meta_path.write_text(json.dumps(metadata, indent=2))


def run(sample_frac: float = 1.0, n_iter: int = 8, models: tuple[str, ...] = MODEL_NAMES,
        horizon: int = config.PRIMARY_HORIZON, output_root: Path | None = None, register: bool = True) -> dict:
    tracking.configure()
    started = time.time()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    version = f"{stamp}-cand" if sample_frac == 1.0 else f"{stamp}-dev"
    root = Path(output_root or tempfile.mkdtemp(prefix="retalix-train-"))
    dirs = train.OutputDirs.from_root(root)
    dirs.create()
    stages: dict[str, float] = {}

    def mark(stage: str, t0: float) -> None:
        stages[stage] = round(time.time() - t0, 1)

    t0 = time.time()
    log("1/9 load")
    catalogue, products = load_catalogue(), load_product_details()
    datasets = {p.stem: file_sha256(p) for p in (config.CATALOGUE_PATH, config.PRODUCT_DETAILS_PATH)}
    mark("load", t0)

    t0 = time.time()
    log("2/9 validate")
    validation = train.validate_and_report(catalogue, products, dirs)
    unexpected = set(validation["incomplete_editions"]) - set(config.CENSORED_EDITIONS)
    if unexpected:
        raise RuntimeError(f"data validation found unexpected incomplete editions {sorted(unexpected)}")
    weekly = train.sample_products(merge_product_details(catalogue, products), sample_frac)
    del catalogue
    history = edition_history(weekly)
    mark("validate", t0)

    t0 = time.time()
    log("3/9 features + leakage guards")
    features = build_features(weekly, horizon, history=history)
    dev, test = train.modelling_sets(features)
    train.check_no_contamination(dev, test)
    assert_no_leakage(history, dev, test, horizon)
    mark("features", t0)

    t0 = time.time()
    log("4/9 train (tuning, selection, threshold, evaluation, calibration)")
    searches, selected, _, test_table = train.train_primary(weekly, history, horizon, list(models), n_iter, dirs)
    relabel_bundle(dirs, horizon, version)
    params = searches[selected].best_params_
    mark("train", t0)

    t0 = time.time()
    log("5/9 chronological fold metrics")
    folds = fold_metrics(selected, params, dev, horizon)
    mark("chronology", t0)

    t0 = time.time()
    log("6-7/9 calibration, SHAP and operational checks")
    service = InferenceService(ModelArtifacts.from_layout(dirs.models, dirs.metadata, dirs.processed, horizon),
                               load_data=False)
    columns = service.columns
    test_features = test[["CatEdition", "ProductKey"] + columns]
    operational = operational_checks(service, test_features)
    probability = service.bundle["reference_probabilities"]
    import pandas as pd

    departments = department_performance(pd.DataFrame({"HierarchyLevel2": test["HierarchyLevel2"].to_numpy(),
                                                       "y": test[config.TARGET].astype(int).to_numpy(),
                                                       "probability": np.asarray(probability)}), min_rows=50)
    summary = build_summary(service, test_features=test_features, test_labels=test[config.TARGET], fold_metrics=folds,
                            departments=departments,
                            data_quality={"incomplete_editions": validation["incomplete_editions"],
                                          "censored_editions": list(config.CENSORED_EDITIONS)},
                            sample_frac=sample_frac, operational=operational)
    mark("checks", t0)

    t0 = time.time()
    log("8/9 compare with production (promotion gates)")
    production = registry.production_summary()
    report = gates.evaluate(summary, production)
    mark("compare", t0)
    log(f"gate decision: {report['decision']} (failed: {', '.join(report['failed']) or 'none'})")

    result = {"model_version": version, "selected_model": selected, "decision": report["decision"],
              "failed_gates": report["failed"], "improvement": report["improvement"],
              "cv": {k: summary["cv"][k] for k in ("roc_auc", "pr_auc")}, "test": summary["test"],
              "calibration": summary["calibration"], "stage_seconds": stages, "output_root": str(root)}
    if not register:
        return result

    log("9/9 log to MLflow and register")
    tags = tracking.lineage_tags(datasets, service.feature_version, {
        "run_kind": "training" if sample_frac == 1.0 else "development", "model_version": version,
        "compared_with": report.get("compared_with") or "", "gate_decision": report["decision"]})
    with tracking.run(tracking.TRAINING_EXPERIMENT, f"train-{version}", tags) as active:
        mlflow.log_params({"algorithm": selected, "horizon": horizon, "sample_frac": sample_frac, "n_iter": n_iter,
                           "candidate_models": ",".join(models), "train_editions": service.metadata["train_editions"],
                           "test_edition": service.metadata["test_edition"],
                           "decision_threshold": service.bundle["threshold"],
                           "medium_floor": service.bundle["risk_medium_floor"],
                           "calibrator_a": service.bundle["calibrator"]["a"],
                           "calibrator_b": service.bundle["calibrator"]["b"],
                           "training_started": datetime.fromtimestamp(started, timezone.utc).isoformat(),
                           **{f"param.{k}": v for k, v in params.items()}})
        mlflow.log_metrics({**tracking.flatten_metrics("cv", {k: summary["cv"][k] for k in ("roc_auc", "pr_auc")}),
                            **{f"cv.fold_{f['edition']}.{m}": f[m] for f in folds for m in ("roc_auc", "pr_auc")},
                            **tracking.flatten_metrics("test", summary["test"]),
                            **tracking.flatten_metrics("calibration", summary["calibration"]),
                            **tracking.flatten_metrics("operational", operational),
                            **{f"stage_seconds.{k}": v for k, v in stages.items()}})
        tracking.log_json(summary, "evaluation/summary.json")
        tracking.log_json(report, "gates/gate_report.json")
        tracking.log_json(test_table.to_dict(orient="records"), "evaluation/model_comparison_test.json")
        mlflow.log_artifacts(str(dirs.figures), "reports/figures")
        mlflow.log_artifacts(str(dirs.results), "reports/results")
        mlflow.log_artifacts(str(dirs.experiments), "experiments")
        with tempfile.TemporaryDirectory() as tmp:
            import shutil

            model_dir = Path(tmp) / "model_dir"
            shutil.copytree(dirs.models, model_dir / "models")
            shutil.copytree(dirs.metadata, model_dir / "metadata")
            info = mlflow.pyfunc.log_model(name="model", python_model=RetalixDiscontinuationModel(),
                                           artifacts={"model_dir": str(model_dir)},
                                           input_example=test_features[columns].head(5),
                                           registered_model_name=tracking.MODEL_NAME)
        result["registry_version"] = registry.register(info, version, service.feature_version, report)
        result["run_id"] = active.info.run_id
    result["seconds"] = round(time.time() - started)
    return result


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Train, evaluate, gate and register a candidate model.")
    parser.add_argument("--sample-frac", type=float, default=1.0)
    parser.add_argument("--n-iter", type=int, default=8)
    parser.add_argument("--models", nargs="+", default=list(MODEL_NAMES), choices=MODEL_NAMES)
    parser.add_argument("--output-root", type=Path, default=None)
    parser.add_argument("--no-register", action="store_true")
    args = parser.parse_args(argv)
    result = run(args.sample_frac, args.n_iter, tuple(args.models), output_root=args.output_root,
                 register=not args.no_register)
    print(json.dumps(to_jsonable(result), indent=2))


if __name__ == "__main__":
    main()
