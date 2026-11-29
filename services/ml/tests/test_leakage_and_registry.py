"""Leakage guards of the training pipeline and the promotion / rollback rules of the registry."""

import numpy as np
import pandas as pd
import pytest

from product_discontinuation import config
from product_discontinuation.features import build_features, edition_history


# ---------------------------------------------------------------------------------------------- leakage
def frame(editions):
    return pd.DataFrame({"CatEdition": editions})


def test_pipeline_rejects_censored_edition_in_training():
    from retalix_ml.mlops.pipeline import LeakageError, assert_no_leakage

    history = pd.DataFrame({"CatEdition": [93, 94], config.TARGET: [1.0, np.nan]})
    with pytest.raises(LeakageError):
        assert_no_leakage(history, frame([90, 94]), frame([93]), 13)
    with pytest.raises(LeakageError):
        assert_no_leakage(history, frame([90, 93]), frame([93]), 13)
    assert_no_leakage(history, frame([89, 92]), frame([93]), 13)


def test_pipeline_rejects_history_with_censored_outcomes():
    from retalix_ml.mlops.pipeline import LeakageError, assert_no_leakage

    history = pd.DataFrame({"CatEdition": [93, 94], config.TARGET: [1.0, 1.0]})
    with pytest.raises(LeakageError):
        assert_no_leakage(history, frame([89]), frame([93]), 13)


def test_edition_history_blanks_censored_outcomes():
    weekly = pd.DataFrame({"CatEdition": [93, 94], "ProductKey": [1, 1], config.TARGET: [True, True]})
    history = edition_history(weekly)
    assert history.loc[history["CatEdition"] == 94, config.TARGET].isna().all()


def test_features_ignore_rows_after_the_prediction_week():
    """Changing any observation after WeeksOut = -13 must not change the features (point-in-time)."""
    weekly = pd.read_parquet(config.PROCESSED_DIR / "app_weekly.parquet")
    product = weekly[weekly["CatEdition"] == 93]["ProductKey"].iloc[0]
    rows = weekly[(weekly["CatEdition"] == 93) & (weekly["ProductKey"] == product)].copy()
    history = pd.read_parquet(config.PROCESSED_DIR / "edition_history.parquet")
    before = build_features(rows, 13, history=history)
    future = rows["WeeksOut"] > -13
    assert future.any()
    rows.loc[future, ["ActualsPerWeek", "ForecastPerWeek", "SalePriceIncVAT"]] *= 100
    rows.loc[future, "Status"] = "RO"
    after = build_features(rows, 13, history=history)
    pd.testing.assert_frame_equal(before, after)


def test_model_features_exclude_status():
    from retalix_ml.inference import InferenceService, ModelArtifacts

    columns = InferenceService(ModelArtifacts.repository_default(), load_data=False).columns
    assert not {"status_ro", "status_ro_share", "status_changes", "Status"} & set(columns)


# ---------------------------------------------------------------------------------------------- registry
@pytest.fixture()
def mlflow_registry(tmp_path, monkeypatch):
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_REGISTRY_URI", uri)
    import mlflow

    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)  # global state: must not point at a previous test's registry
    # with a sqlite store MLflow defaults artifacts to ./mlruns in the CWD; keep them in the test's tmp dir
    mlflow.create_experiment("registry-test", artifact_location=(tmp_path / "artifacts").as_uri())
    mlflow.set_experiment(experiment_name="registry-test")
    return tmp_path


def _register(label: str, decision: str, approved_by=None):
    import mlflow
    import mlflow.pyfunc

    from retalix_ml.mlops import registry, tracking

    class Model(mlflow.pyfunc.PythonModel):
        def predict(self, context, model_input, params=None):
            return model_input

    report = {"decision": decision, "passed": decision != "rejected",
              "failed": [] if decision != "rejected" else ["cv_pr_auc_non_inferior"]}
    with mlflow.start_run():
        tracking.log_json(report, "gates/gate_report.json")
        tracking.log_json({"cv": {"pr_auc": 0.7, "roc_auc": 0.85, "folds": [{"pr_auc": 0.6}]},
                           "test": {"pr_auc": 0.9, "roc_auc": 0.95},
                           "calibration": {"brier": 0.09, "ece": 0.09}}, "evaluation/summary.json")
        info = mlflow.pyfunc.log_model(name="model", python_model=Model(),
                                       registered_model_name=tracking.MODEL_NAME)
    return registry.register(info, label, "fs-test", report, approved_by=approved_by)


def test_promotion_requires_eligible_gate_decision(mlflow_registry):
    from retalix_ml.mlops import registry

    _register("1.0", "eligible", approved_by="baseline")
    registry.client().set_registered_model_alias(registry.MODEL_NAME, registry.PRODUCTION, "1")
    _register("2.0", "rejected")
    _register("3.0", "no_improvement")
    for label in ("2.0", "3.0"):
        with pytest.raises(registry.RegistryError):
            registry.promote(label, approved_by="planner@example.com")
    assert registry.alias_version(registry.PRODUCTION).tags["model_version"] == "1.0"


def test_promote_and_rollback(mlflow_registry):
    from retalix_ml.mlops import registry

    _register("1.0", "eligible", approved_by="baseline")
    registry.client().set_registered_model_alias(registry.MODEL_NAME, registry.PRODUCTION, "1")
    candidate = _register("2.0", "eligible")
    assert str(registry.alias_version(registry.CANDIDATE).version) == candidate
    assert registry.find_version("2.0").tags["validation_status"] == "pending_approval"

    result = registry.promote("2.0", approved_by="lead@example.com")
    assert result["previous_version"] == "1.0"
    assert registry.alias_version(registry.PRODUCTION).tags["model_version"] == "2.0"
    assert registry.alias_version(registry.PREVIOUS).tags["model_version"] == "1.0"
    promoted = registry.find_version("2.0")
    assert promoted.tags["validation_status"] == "approved" and promoted.tags["approved_by"] == "lead@example.com"
    assert registry.alias_version(registry.CANDIDATE) is None
    with pytest.raises(registry.RegistryError):
        registry.promote("2.0", approved_by="lead@example.com")

    back = registry.rollback(reason="calibration drift on live edition")
    assert back == {"restored_version": "1.0", "rolled_back_version": "2.0",
                    "reason": "calibration drift on live edition"}
    assert registry.alias_version(registry.PRODUCTION).tags["model_version"] == "1.0"
    assert registry.find_version("2.0").tags["archived"] == "true"
    with pytest.raises(registry.RegistryError):
        registry.rollback(reason="again")  # no previous-production left


def test_compare_versions(mlflow_registry):
    from retalix_ml.mlops import registry

    _register("1.0", "eligible", approved_by="baseline")
    _register("2.0", "eligible")
    comparison = registry.compare("1.0", "2.0")
    assert set(comparison) == {"1.0", "2.0"} and comparison["1.0"]["cv_pr_auc"] == 0.7
