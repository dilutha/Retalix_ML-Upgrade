"""Monitoring policy: no fabricated metrics for unlabelled editions, and correct alert classification."""
import numpy as np
import pandas as pd
import pytest

from product_discontinuation import config
from retalix_ml.inference import InferenceService, ModelArtifacts
from retalix_ml.mlops import monitoring as policy


@pytest.fixture(scope="module")
def service():
    return InferenceService(ModelArtifacts.repository_default())


def test_live_edition_has_no_performance_or_calibration(service):
    features, preds = service.score_edition(94)
    report = policy.live_report(service.bundle, features, preds)
    assert report["labels_available"] is False
    assert report["performance"] is None and report["calibration"] is None
    assert not {a.category for a in report["alerts"]} & {"performance_degradation", "calibration_deterioration",
                                                        "concept_drift"}


def test_live_edition_reproduces_existing_monitoring_summary(service):
    """Prediction PSI and drifting features equal reports/results/monitoring_summary.json (written by monitor.py)."""
    import json

    expected = json.loads((config.RESULTS_DIR / "monitoring_summary.json").read_text())
    features, preds = service.score_edition(94)
    report = policy.live_report(service.bundle, features, preds)
    assert report["prediction_psi"] == pytest.approx(expected["prediction_psi_vs_test"], abs=1e-12)
    significant = {d["feature"] for d in report["drift"] if d["status"] == "significant" and d["drift_type"] == "feature"}
    assert significant == set(expected["features_with_significant_drift"])


def test_structural_feature_does_not_raise_data_drift(service):
    features, preds = service.score_edition(94)
    report = policy.live_report(service.bundle, features, preds)
    spring = next(d for d in report["drift"] if d["feature"] == "SpringSummer")
    assert spring["status"] == "significant" and spring["is_structural"]
    data_drift = next(a for a in report["alerts"] if a.category == "data_drift" and a.metric == "max_feature_psi")
    assert "SpringSummer" not in data_drift.message


def test_labels_for_censored_edition_is_refused(service):
    _, preds = service.score_edition(94)
    with pytest.raises(ValueError, match="censored"):
        policy.labels_for(service.weekly, preds, 94)


def test_backtest_requires_every_label(service):
    features, preds = service.score_edition(93)
    labels = policy.labels_for(service.weekly, preds, 93).astype(float)
    labels.iloc[0] = np.nan
    with pytest.raises(ValueError):
        policy.backtest_report(service.bundle, service.metadata, features, preds, labels)


def test_backtest_reproduces_held_out_metrics(service):
    features, preds = service.score_edition(93)
    labels = policy.labels_for(service.weekly, preds, 93)
    report = policy.backtest_report(service.bundle, service.metadata, features, preds, labels)
    assert report["performance"]["roc_auc"] == pytest.approx(0.95182, abs=1e-5)
    assert report["calibration"]["brier"] == pytest.approx(0.08842, abs=1e-5)
    assert report["calibration"]["ece_10_quantile_bins"] == pytest.approx(0.09312, abs=1e-5)
    assert not {a.category for a in report["alerts"]} & {"performance_degradation", "calibration_deterioration"}
    assert any(d["note"] for d in report["performance"]["departments"])  # fully discontinued departments


def test_degradation_with_shuffled_labels(service):
    features, preds = service.score_edition(93)
    labels = policy.labels_for(service.weekly, preds, 93).sample(frac=1, random_state=0).reset_index(drop=True)
    report = policy.backtest_report(service.bundle, service.metadata, features, preds, labels)
    categories = {a.category for a in report["alerts"]}
    assert "performance_degradation" in categories
    assert policy.alert_level(report["alerts"]) == "critical"
    # Inputs drifted in edition 93 as well, so this is not classified as concept drift.
    assert "concept_drift" not in categories


def test_concept_drift_when_performance_drops_without_input_drift(service, monkeypatch):
    features, preds = service.score_edition(93)
    labels = policy.labels_for(service.weekly, preds, 93).sample(frac=1, random_state=1).reset_index(drop=True)
    real = policy.live_report

    def no_input_drift(*args, **kwargs):
        report = real(*args, **kwargs)
        return {**report, "alerts": [a for a in report["alerts"] if a.category != "data_drift"]}

    monkeypatch.setattr(policy, "live_report", no_input_drift)
    report = policy.backtest_report(service.bundle, service.metadata, features, preds, labels)
    assert "concept_drift" in {a.category for a in report["alerts"]}


def test_alert_level():
    assert policy.alert_level([]) == "ok"
    assert policy.alert_level([policy.Alert("data_drift", "warning", "m")]) == "warning"
    assert policy.alert_level([policy.Alert("data_drift", "warning", "m"),
                               policy.Alert("prediction_drift", "critical", "m")]) == "critical"


def test_department_performance_handles_single_class_departments():
    frame = pd.DataFrame({"HierarchyLevel2": ["1"] * 300 + ["2"] * 300,
                          "y": [1] * 300 + [0, 1] * 150, "probability": np.linspace(0, 1, 600)})
    rows = {r["department"]: r for r in policy.department_performance(frame, min_rows=50)}
    assert rows[1]["roc_auc"] is None and rows[1]["note"]
    assert rows[2]["roc_auc"] is not None
