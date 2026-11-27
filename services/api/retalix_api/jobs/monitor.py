"""Monitoring job: drift for the live edition, performance + calibration for editions with real outcomes.

* Live (censored) editions: feature PSI, prediction PSI, unseen-department share. labels_available = false and
  the database CHECK refuses any performance or calibration payload for such a run.
* Labelled editions (back-test): additionally ROC-AUC, PR-AUC, precision/recall at the decision threshold, Brier,
  log loss, ECE, reliability table and per-department performance.
* Alerts follow retalix_ml.mlops.monitoring (documented thresholds) and never trigger retraining.
* Results are written to model_monitoring_runs / drift_metrics and, if MLFLOW_TRACKING_URI is set, to MLflow.

Usage: python -m retalix_api.jobs.monitor [--editions 93 94]
"""
from __future__ import annotations

import json
import logging
import os

from sqlalchemy import text

from product_discontinuation import config
from product_discontinuation.persistence import to_jsonable
from retalix_ml.inference import InferenceService
from retalix_ml.mlops.monitoring import NOTES, alert_level, backtest_report, labels_for, live_report

from ..database.session import get_engine
from .batch_score import _load_service
from .common import setup

logger = logging.getLogger("retalix_api.jobs.monitor")


def _log_to_mlflow(report: dict, edition: int, run_type: str, model_version: str) -> str | None:
    if not os.environ.get("MLFLOW_TRACKING_URI"):
        return None
    try:
        from retalix_ml.mlops.tracking import log_monitoring_run

        return log_monitoring_run(report, edition, run_type, model_version)
    except Exception as err:
        logger.warning("could not log monitoring run to MLflow", extra={"error": str(err)})
        return None


def monitor_edition(service: InferenceService, edition: int, triggered_by: str = "cli") -> dict:
    labelled = edition not in config.CENSORED_EDITIONS
    run_type = "backtest" if labelled else "live"
    engine = get_engine()
    with engine.begin() as conn:
        model_id = conn.execute(text("select id from model_versions where version = :v"),
                                {"v": service.model_version}).scalar_one()
        run_id = conn.execute(text("""
            insert into model_monitoring_runs (model_version_id, edition_number, run_type, labels_available,
                                               triggered_by)
            values (:m, :e, :t, :l, :by) returning id"""),
                              {"m": model_id, "e": edition, "t": run_type, "l": labelled, "by": triggered_by}).scalar_one()
    try:
        features, preds = service.score_edition(edition)
        if labelled:
            report = backtest_report(service.bundle, service.metadata, features, preds,
                                     labels_for(service.weekly, preds, edition))
        else:
            report = live_report(service.bundle, features, preds)
        alerts = [a.as_dict() for a in report["alerts"]]
        mlflow_run = _log_to_mlflow({**report, "alerts": alerts}, edition, run_type, service.model_version)
        summary = report["summary"]
        with engine.begin() as conn:
            conn.execute(text("""
                update model_monitoring_runs set status = 'succeeded', finished_at = now(), n_predictions = :n,
                  mean_probability = :mean, predicted_positive_rate = :ppr, share_high = :high, share_medium = :medium,
                  share_low = :low, prediction_psi = :psi, performance = cast(:performance as jsonb),
                  calibration = cast(:calibration as jsonb), alerts = cast(:alerts as jsonb), alert_level = :level,
                  mlflow_run_id = :mlflow where id = :id"""), {
                "n": summary["n_predictions"], "mean": summary["mean_probability"],
                "ppr": summary["predicted_positive_rate"], "high": summary["share_high_risk"],
                "medium": summary["share_medium_risk"], "low": summary["share_low_risk"],
                "psi": report["prediction_psi"],
                "performance": json.dumps(to_jsonable(report["performance"])) if report["performance"] else None,
                "calibration": json.dumps(to_jsonable(report["calibration"])) if report["calibration"] else None,
                "alerts": json.dumps(to_jsonable(alerts)), "level": alert_level(report["alerts"]),
                "mlflow": mlflow_run, "id": run_id})
            for metric in report["drift"]:
                conn.execute(text("""
                    insert into drift_metrics (monitoring_run_id, drift_type, feature, psi, status, is_structural, note)
                    values (:run, :drift_type, :feature, :psi, :status, :is_structural, :note)"""),
                             {**metric, "run": run_id})
        logger.info("monitoring finished", extra={"edition": edition, "run_type": run_type,
                                                  "alert_level": alert_level(report["alerts"])})
        return {"run_id": str(run_id), "edition": edition, "run_type": run_type, "labels_available": labelled,
                "alert_level": alert_level(report["alerts"]), "alerts": alerts,
                "prediction_psi": report["prediction_psi"],
                "performance": {k: report["performance"][k] for k in ("roc_auc", "pr_auc", "precision", "recall")}
                if report["performance"] else None}
    except Exception as err:
        with engine.begin() as conn:
            conn.execute(text("update model_monitoring_runs set status = 'failed', finished_at = now(), error = :e "
                              "where id = :id"), {"e": f"{type(err).__name__}: {err}"[:2000], "id": run_id})
        raise


def main(argv=None) -> None:
    parser = setup("Run drift / performance monitoring for the production model.")
    parser.add_argument("--editions", type=int, nargs="+", default=None)
    args = parser.parse_args(argv)
    service = _load_service()
    editions = args.editions or [e for e in service.editions
                                 if e == config.TEST_EDITION or e in config.CENSORED_EDITIONS]
    results = [monitor_edition(service, e) for e in editions]
    print(json.dumps(to_jsonable({"thresholds": NOTES, "runs": results}), indent=2))


if __name__ == "__main__":
    main()
