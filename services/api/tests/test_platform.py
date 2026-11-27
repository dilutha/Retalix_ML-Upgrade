"""Model intelligence, monitoring and administration endpoints."""
import pytest

from .conftest import USERS, auth

pytestmark = pytest.mark.db


def test_viewer_sees_model_versions_but_not_evaluation_metrics(client):
    """RLS on model_evaluations: viewers get the registry view only."""
    models = client.get("/api/v1/models", headers=auth("viewer")).json()
    model = next(m for m in models if m["version"] == "1.1.0")
    assert model["stage"] == "production" and model["headline"] == {}


def test_models_list_with_verified_headline_metrics(client):
    models = client.get("/api/v1/models", headers=auth("analyst")).json()
    model = next(m for m in models if m["version"] == "1.1.0")
    assert model["stage"] == "production" and model["algorithm"] == "hist_gradient_boosting"
    assert model["headline"]["test_roc_auc"] == pytest.approx(0.9518, abs=1e-4)
    assert model["headline"]["test_pr_auc"] == pytest.approx(0.9147, abs=1e-4)
    assert model["headline"]["cv_roc_auc"] == pytest.approx(0.8459, abs=1e-4)
    assert model["headline"]["cv_pr_auc"] == pytest.approx(0.6988, abs=1e-4)
    assert model["headline"]["test_brier"] == pytest.approx(0.0884, abs=1e-4)
    assert model["headline"]["test_log_loss"] == pytest.approx(0.3068, abs=1e-4)
    assert 94 not in model["train_editions"]


def test_current_model_matches_what_is_served(client):
    body = client.get("/api/v1/models/current", headers=auth("viewer")).json()
    assert body["version"] == "1.1.0" and body["serving"]["matches_registry"] is True
    assert body["calibration_params"]["method"] == "platt"
    assert body["lineage"]["train_editions"] == [89, 90, 91, 92] and body["lineage"]["test_edition"] == 93


def test_metrics_include_cv_folds_departments_and_comparison(client):
    body = client.get("/api/v1/models/1.1.0/metrics", headers=auth("analyst")).json()
    types = {e["evaluation_type"] for e in body["evaluations"]}
    assert {"holdout_test", "chronological_cv", "cv_fold", "calibration", "model_comparison", "department"} <= types
    folds = {e["edition_number"] for e in body["evaluations"] if e["evaluation_type"] == "cv_fold"}
    assert folds == {90, 91, 92}
    algorithms = {e["segment"] for e in body["evaluations"] if e["evaluation_type"] == "model_comparison"}
    assert algorithms == {"hist_gradient_boosting", "logistic_regression", "random_forest"}


def test_viewer_cannot_read_detailed_metrics_or_monitoring(client):
    assert client.get("/api/v1/models/1.1.0/metrics", headers=auth("viewer")).status_code == 403
    assert client.get("/api/v1/monitoring/overview", headers=auth("viewer")).status_code == 403


def test_unknown_model_is_404(client):
    assert client.get("/api/v1/models/9.9.9", headers=auth("viewer")).status_code == 404


def test_monitoring_overview_separates_live_and_backtest(client):
    body = client.get("/api/v1/monitoring/overview", headers=auth("analyst")).json()
    live, backtest = body["latest_live"], body["latest_backtest"]
    assert live["edition_number"] == 94 and live["labels_available"] is False
    assert live["performance"] is None and live["calibration"] is None
    assert backtest["edition_number"] == 93 and backtest["labels_available"] is True
    assert backtest["performance"]["roc_auc"] > 0.5 and backtest["calibration"]["brier"] > 0
    categories = {a["category"] for a in body["alerts"]}
    assert categories <= {"data_drift", "prediction_drift", "performance_degradation", "calibration_deterioration",
                          "concept_drift"}
    assert any("not known" in note for note in body["notes"])


def test_drift_metrics_mark_structural_features(client):
    body = client.get("/api/v1/monitoring/drift", headers=auth("analyst")).json()
    assert body["run"]["edition_number"] == 94
    features = {m["feature"]: m for m in body["metrics"] if m["drift_type"] == "feature"}
    assert features["SpringSummer"]["is_structural"] is True and features["SpringSummer"]["note"]
    assert any(m["drift_type"] == "prediction" for m in body["metrics"])
    assert body["thresholds"] == {"psi_moderate": 0.1, "psi_significant": 0.25}


def test_calibration_endpoint(client):
    body = client.get("/api/v1/monitoring/calibration", headers=auth("planner")).json()
    splits = {e["dataset_split"]: e for e in body["evaluations"]}
    assert splits["test_calibrated"]["brier"] == pytest.approx(0.0884, abs=1e-4)
    assert splits["test_calibrated"]["brier"] < splits["test_raw"]["brier"]
    assert body["reliability"] and body["calibrator"]["method"] == "platt"


def test_admin_user_management_and_audit(client):
    users = client.get("/api/v1/admin/users", headers=auth("admin")).json()
    assert {u["email"] for u in users} >= {"viewer@retalix.test", "admin@retalix.test"}
    response = client.patch(f"/api/v1/admin/users/{USERS['viewer']}", json={"role": "analyst"},
                            headers=auth("admin"))
    assert response.status_code == 200 and response.json()["role"] == "analyst"
    assert client.get("/api/v1/auth/me", headers=auth("viewer")).json()["role"] == "analyst"
    client.patch(f"/api/v1/admin/users/{USERS['viewer']}", json={"role": "viewer"}, headers=auth("admin"))
    audit = client.get("/api/v1/admin/audit-logs", params={"entity_type": "user_roles"}, headers=auth("admin")).json()
    assert audit["total"] >= 2 and audit["items"][0]["actor_email"] == "admin@retalix.test"


def test_admin_cannot_demote_self(client):
    response = client.patch(f"/api/v1/admin/users/{USERS['admin']}", json={"role": "viewer"}, headers=auth("admin"))
    assert response.status_code == 403


def test_non_admin_cannot_manage_users(client):
    for user in ("planner", "analyst", "viewer"):
        assert client.get("/api/v1/admin/users", headers=auth(user)).status_code == 403
        assert client.patch(f"/api/v1/admin/users/{USERS['viewer']}", json={"role": "admin"},
                            headers=auth(user)).status_code == 403


def test_profile_update(client):
    body = client.patch("/api/v1/auth/me", json={"full_name": "Vera Viewer"}, headers=auth("viewer")).json()
    assert body["full_name"] == "Vera Viewer"
