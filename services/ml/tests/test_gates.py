"""Promotion gates: a model is promoted for the right reasons, never on ROC-AUC alone."""
import copy

import pytest

from retalix_ml.mlops.gates import evaluate

FEATURES = ["log_price", "log_actuals", "HierarchyLevel2", "Supplier"]


def summary(**overrides):
    base = {
        "model_version": "base", "feature_columns": FEATURES, "train_editions": [89, 90, 91, 92], "test_edition": 93,
        "sample_frac": 1.0,
        "cv": {"roc_auc": 0.846, "pr_auc": 0.699, "folds": [{"edition": 90, "pr_auc": 0.84, "roc_auc": 0.91},
                                                           {"edition": 91, "pr_auc": 0.63, "roc_auc": 0.79},
                                                           {"edition": 92, "pr_auc": 0.62, "roc_auc": 0.84}]},
        "test": {"roc_auc": 0.952, "pr_auc": 0.915},
        "calibration": {"brier": 0.0884, "brier_of_base_rate": 0.2315, "ece": 0.093, "log_loss": 0.307},
        "departments": [{"department": 1, "n": 2000, "roc_auc": 0.80}, {"department": 2, "n": 900, "roc_auc": 0.72},
                        {"department": 3, "n": 50, "roc_auc": 0.40}],
        "data_quality": {"incomplete_editions": [94]},
        "operational": {"loads": True, "sklearn_match": True, "parity_max_diff": 0.0,
                        "shap_max_additivity_error": 1e-15, "latency_p95_ms": 20.0},
    }
    for path, value in overrides.items():
        target = base
        *parents, leaf = path.split(".")
        for p in parents:
            target = target[p]
        target[leaf] = value
    return base


def test_first_model_with_all_hard_gates_is_eligible():
    report = evaluate(summary(), None)
    assert report["decision"] == "eligible" and report["passed"]


def test_identical_candidate_is_not_promoted():
    report = evaluate(summary(), summary())
    assert report["passed"] and report["decision"] == "no_improvement"


def test_material_pr_auc_gain_is_eligible():
    candidate = summary(**{"cv.pr_auc": 0.712})
    assert evaluate(candidate, summary())["decision"] == "eligible"


def test_higher_roc_auc_alone_does_not_win():
    """Better ROC-AUC everywhere but worse chronological PR-AUC -> rejected."""
    candidate = summary(**{"cv.roc_auc": 0.90, "test.roc_auc": 0.97, "cv.pr_auc": 0.67})
    report = evaluate(candidate, summary())
    assert report["decision"] == "rejected" and "cv_pr_auc_non_inferior" in report["failed"]


def test_tiny_roc_gain_without_pr_or_calibration_gain_keeps_production():
    candidate = summary(**{"cv.roc_auc": 0.86, "test.roc_auc": 0.96})
    assert evaluate(candidate, summary())["decision"] == "no_improvement"


@pytest.mark.parametrize("overrides,gate", [
    ({"train_editions": [89, 90, 91, 92, 94]}, "no_censored_training_editions"),
    ({"sample_frac": 0.1}, "trained_on_full_dataset"),
    ({"feature_columns": FEATURES + ["status_ro"]}, "status_features_excluded"),
    ({"test_edition": 92}, "test_edition_after_training_editions"),
    ({"data_quality.incomplete_editions": [92, 94]}, "validation_found_no_unexpected_incomplete_editions"),
    ({"operational.parity_max_diff": 1e-4}, "prediction_parity"),
    ({"operational.sklearn_match": False}, "sklearn_version_matches_runtime"),
    ({"operational.shap_max_additivity_error": 1e-3}, "shap_additivity"),
    ({"operational.latency_p95_ms": 5000.0}, "latency_p95_ms"),
    ({"calibration.ece": 0.2}, "calibrated_ece"),
    ({"calibration.brier": 0.3}, "calibrated_brier_beats_base_rate"),
])
def test_hard_gate_failures_reject(overrides, gate):
    report = evaluate(summary(**overrides, **{"cv.pr_auc": 0.75}), summary())
    assert report["decision"] == "rejected" and gate in report["failed"]


def test_worse_calibration_rejects_even_with_better_ranking():
    candidate = summary(**{"cv.pr_auc": 0.75, "calibration.brier": 0.10})
    report = evaluate(candidate, summary())
    assert "calibrated_brier_non_inferior" in report["failed"]


def test_weaker_worst_department_rejects():
    candidate = copy.deepcopy(summary(**{"cv.pr_auc": 0.75}))
    candidate["departments"][1]["roc_auc"] = 0.60
    assert "worst_department_auc_non_inferior" in evaluate(candidate, summary())["failed"]


def test_small_departments_are_ignored():
    candidate = copy.deepcopy(summary(**{"cv.pr_auc": 0.75}))
    candidate["departments"][2]["roc_auc"] = 0.10  # n = 50 < 200
    assert evaluate(candidate, summary())["decision"] == "eligible"


def test_report_documents_policy_reasons():
    report = evaluate(summary(), summary())
    assert all(v["reason"] for v in report["policy"].values())
    assert {g["category"] for g in report["gates"]} >= {"data_quality", "leakage", "chronology", "operational",
                                                        "calibration", "chronological", "department"}
