"""Monitoring policy: what is measured, when an alert is raised, and which kind of problem it indicates.

The measurements themselves come from the existing `product_discontinuation.monitoring` functions (PSI, prediction
summary) and `calibration` / `evaluation` metrics. This module adds the alert rules and the classification of
alerts into five distinct failure modes:

* data_drift                 input distributions moved away from the training data (labels not needed)
* prediction_drift           the distribution of scores moved away from the reference (labels not needed)
* performance_degradation    ranking quality fell, measurable only when real outcomes exist
* calibration_deterioration  probabilities stopped matching observed rates, needs real outcomes
* concept_drift              performance fell although inputs did not drift: the input -> outcome relation changed

Alerts never trigger retraining. They are recommendations to investigate (docs/MODEL_LIFECYCLE.md).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from product_discontinuation import config
from product_discontinuation.calibration import probability_metrics, reliability_table
from product_discontinuation.evaluation import classification_metrics
from product_discontinuation.monitoring import (
    PSI_MODERATE,
    PSI_SIGNIFICANT,
    feature_drift_report,
    prediction_drift,
    prediction_summary,
)

# Features whose PSI is large by construction and must not raise a data-drift alert on their own.
STRUCTURAL_FEATURES = {
    "SpringSummer": ("Every catalogue edition is a single season while the training reference mixes both seasons, "
                     "so this PSI is large by construction and is not evidence of drift."),
}


@dataclass(frozen=True)
class Thresholds:
    """Alert thresholds and why they were chosen."""

    psi_moderate: float = PSI_MODERATE          # industry convention: 0.1 = moderate shift
    psi_significant: float = PSI_SIGNIFICANT    # 0.25 = significant shift
    unseen_department_share: float = 0.05       # model is department-dependent: 0.57-0.77 AUC on unseen departments
    roc_auc_drop_warning: float = 0.05          # CV fold-to-fold spread is about +/-0.05 (0.79-0.91)
    roc_auc_drop_critical: float = 0.10
    pr_auc_drop_warning: float = 0.10           # PR-AUC varies more across editions (std 0.10 in CV)
    ece_warning: float = 0.10                   # edition 93 calibrated ECE is 0.093; above 0.10 is worse than validated
    min_rows_for_metrics: int = 200


THRESHOLDS = Thresholds()
NOTES = asdict(THRESHOLDS)


@dataclass
class Alert:
    category: str
    severity: str
    message: str
    metric: str | None = None
    value: float | None = None
    threshold: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in asdict(self).items()}


def alert_level(alerts: list[Alert]) -> str:
    severities = {a.severity for a in alerts}
    return "critical" if "critical" in severities else "warning" if "warning" in severities else "ok"


def _float(value) -> float | None:
    return None if value is None or (isinstance(value, float) and np.isnan(value)) else float(value)


def live_report(bundle: dict, features: pd.DataFrame, preds: pd.DataFrame,
                thresholds: Thresholds = THRESHOLDS) -> dict[str, Any]:
    """Drift-only monitoring for an edition without outcomes. Never computes accuracy-type metrics."""
    drift = feature_drift_report(bundle["drift_reference"], features)
    drift["is_structural"] = drift["feature"].isin(STRUCTURAL_FEATURES)
    drift["note"] = drift["feature"].map(STRUCTURAL_FEATURES)
    prediction_psi = float(prediction_drift(bundle["reference_probabilities"], preds["probability"]))
    summary = prediction_summary(preds)

    known_departments = set(bundle["input_profile"]["categories"].get("HierarchyLevel2", []))
    unseen_share = float((~features["HierarchyLevel2"].astype(str).isin(known_departments)).mean())

    alerts: list[Alert] = []
    drifting = drift[(drift["status"] == "significant") & ~drift["is_structural"]]
    if not drifting.empty:
        alerts.append(Alert("data_drift", "warning",
                            f"{len(drifting)} input feature(s) shifted significantly from the training data "
                            f"(PSI >= {thresholds.psi_significant}): {', '.join(drifting['feature'])}.",
                            "max_feature_psi", float(drifting["psi"].max()), thresholds.psi_significant))
    if prediction_psi >= thresholds.psi_significant:
        alerts.append(Alert("prediction_drift", "critical", "The score distribution shifted significantly from the "
                            "held-out reference edition.", "prediction_psi", prediction_psi, thresholds.psi_significant))
    elif prediction_psi >= thresholds.psi_moderate:
        alerts.append(Alert("prediction_drift", "warning", "The score distribution shifted moderately from the "
                            "held-out reference edition.", "prediction_psi", prediction_psi, thresholds.psi_moderate))
    if unseen_share > thresholds.unseen_department_share:
        alerts.append(Alert("data_drift", "warning", f"{unseen_share:.1%} of products are in departments the model "
                            "rarely or never saw in training, where its ranking is known to be weaker.",
                            "unseen_department_share", unseen_share, thresholds.unseen_department_share))
    return {
        "labels_available": False,
        "summary": summary,
        "prediction_psi": prediction_psi,
        "unseen_department_share": unseen_share,
        "drift": [{"drift_type": "feature", "feature": r.feature, "psi": _float(r.psi), "status": r.status,
                   "is_structural": bool(r.is_structural), "note": r.note if isinstance(r.note, str) else None}
                  for r in drift.itertuples()]
                 + [{"drift_type": "prediction", "feature": "probability", "psi": prediction_psi,
                     "status": "significant" if prediction_psi >= thresholds.psi_significant else
                     "moderate" if prediction_psi >= thresholds.psi_moderate else "stable",
                     "is_structural": False,
                     "note": "Calibrated probabilities compared with the held-out test edition's scores (the stored "
                             "reference); PSI is 0 by construction when the evaluated edition is that edition."}],
        "performance": None,
        "calibration": None,
        "alerts": alerts,
    }


def department_performance(frame: pd.DataFrame, min_rows: int) -> list[dict[str, Any]]:
    rows = []
    for department, group in frame.groupby("HierarchyLevel2"):
        y, p = group["y"].to_numpy(), group["probability"].to_numpy()
        both = len(np.unique(y)) == 2
        rows.append({"department": int(department) if str(department).lstrip("-").isdigit() else str(department),
                     "n": len(group), "observed_rate": float(y.mean()), "mean_predicted": float(p.mean()),
                     "roc_auc": float(roc_auc_score(y, p)) if both and len(group) >= min_rows else None,
                     "pr_auc": float(average_precision_score(y, p)) if both and len(group) >= min_rows else None,
                     "note": None if both else "single outcome class (e.g. department discontinued in full)"})
    return sorted(rows, key=lambda r: -r["n"])


def backtest_report(bundle: dict, metadata: dict, features: pd.DataFrame, preds: pd.DataFrame, labels: pd.Series,
                    thresholds: Thresholds = THRESHOLDS) -> dict[str, Any]:
    """Monitoring for an edition whose real outcomes are known: performance, calibration, departments, drift."""
    if labels.isna().any():
        raise ValueError("backtest monitoring requires a real outcome for every product")
    live = live_report(bundle, features, preds, thresholds)
    y, probability = labels.astype(int).to_numpy(), preds["probability"].to_numpy()
    if len(y) < thresholds.min_rows_for_metrics or len(np.unique(y)) < 2:
        raise ValueError("not enough labelled rows with both outcomes for performance monitoring")
    metrics = classification_metrics(y, probability, bundle["threshold"])
    calibration = probability_metrics(y, probability)
    reliability = reliability_table(y, probability).to_dict(orient="records")
    frame = pd.DataFrame({"HierarchyLevel2": features["HierarchyLevel2"].to_numpy(), "y": y,
                          "probability": probability})
    departments = department_performance(frame, min_rows=50)

    cv = next(r for r in metadata["cv_summary"] if r["model"] == metadata["model_name"])
    expected_roc, expected_pr = float(cv["cv_roc_auc"]), float(cv["cv_pr_auc"])
    alerts = list(live["alerts"])
    roc_drop, pr_drop = expected_roc - metrics["roc_auc"], expected_pr - metrics["pr_auc"]
    degraded = False
    if roc_drop >= thresholds.roc_auc_drop_critical:
        alerts.append(Alert("performance_degradation", "critical", "ROC-AUC fell well below the chronological "
                            "validation level.", "roc_auc", metrics["roc_auc"], expected_roc - thresholds.roc_auc_drop_critical))
        degraded = True
    elif roc_drop >= thresholds.roc_auc_drop_warning:
        alerts.append(Alert("performance_degradation", "warning", "ROC-AUC fell below the chronological validation "
                            "level.", "roc_auc", metrics["roc_auc"], expected_roc - thresholds.roc_auc_drop_warning))
        degraded = True
    if pr_drop >= thresholds.pr_auc_drop_warning:
        alerts.append(Alert("performance_degradation", "warning", "PR-AUC fell below the chronological validation "
                            "level.", "pr_auc", metrics["pr_auc"], expected_pr - thresholds.pr_auc_drop_warning))
        degraded = True
    if calibration["ece_10_quantile_bins"] > thresholds.ece_warning:
        alerts.append(Alert("calibration_deterioration", "warning", "Calibrated probabilities no longer match observed "
                            "rates as closely as validated.", "ece", calibration["ece_10_quantile_bins"],
                            thresholds.ece_warning))
    if calibration["brier"] >= calibration["brier_of_base_rate"]:
        alerts.append(Alert("calibration_deterioration", "critical", "Probabilities are no better than predicting the "
                            "base rate.", "brier", calibration["brier"], calibration["brier_of_base_rate"]))
    input_drift = any(a.category == "data_drift" for a in live["alerts"])
    if degraded and not input_drift:
        alerts.append(Alert("concept_drift", "warning", "Performance fell while inputs did not drift significantly: "
                            "the relation between inputs and outcomes may have changed."))
    return {**live, "labels_available": True, "alerts": alerts,
            "performance": {**{k: _float(v) if isinstance(v, float) else v for k, v in metrics.items()},
                            "expected_cv_roc_auc": expected_roc, "expected_cv_pr_auc": expected_pr,
                            "departments": departments},
            "calibration": {**calibration, "reliability": reliability}}


def labels_for(weekly: pd.DataFrame, preds: pd.DataFrame, edition: int) -> pd.Series:
    """Real outcomes for an edition, aligned to `preds`. Raises for censored editions."""
    if edition in config.CENSORED_EDITIONS:
        raise ValueError(f"edition {edition} is censored: its outcomes are unknown")
    outcomes = (weekly[weekly["CatEdition"] == edition][config.GROUP_KEYS + [config.TARGET]]
                .drop_duplicates(config.GROUP_KEYS))
    merged = preds[config.GROUP_KEYS].merge(outcomes, on=config.GROUP_KEYS, how="left", validate="one_to_one")
    return merged[config.TARGET]
