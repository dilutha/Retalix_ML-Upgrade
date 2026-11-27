"""Prediction parity: the platform's inference service must reproduce the existing scoring exactly.

References:
1. `predict.predict_weekly` called directly (the path used by the Streamlit app and monitor.py).
2. The prediction log written by `python -m product_discontinuation.monitor` for model 1.1.0
   (deployment/logs/prediction_log.csv), an independent artefact produced before this platform existed.
3. The calibrated held-out probabilities saved inside the bundle (`reference_probabilities`).
"""
import numpy as np
import pandas as pd
import pytest

from product_discontinuation import config
from product_discontinuation.predict import predict_weekly
from retalix_ml.inference import InferenceService, ModelArtifacts, ProductNotFoundError, ScenarioError, ScenarioInputs

TOLERANCE = 1e-9  # defined numerical tolerance for probability parity


@pytest.fixture(scope="module")
def service():
    return InferenceService(ModelArtifacts.repository_default())


def test_model_identity(service):
    info = service.info()
    assert info["model_version"] == "1.1.0"
    assert info["algorithm"] == "hist_gradient_boosting"
    assert info["horizon"] == 13
    assert len(info["feature_columns"]) == 20
    assert info["feature_version"].startswith("fs-h13-")
    assert info["calibrator"]["method"] == "platt"
    assert info["decision_threshold"] == pytest.approx(0.2825334577996326, abs=1e-12)
    assert info["medium_floor"] == pytest.approx(0.1438551611639104, abs=1e-12)


@pytest.mark.parametrize("edition", [93, 94])
def test_matches_existing_predict_weekly(service, edition):
    _, preds = service.score_edition(edition)
    rows = service.weekly[service.weekly["CatEdition"] == edition].drop(columns=[config.TARGET])
    _, reference = predict_weekly(service.bundle, rows, history=service.history)
    merged = preds.merge(reference, on=config.GROUP_KEYS, suffixes=("", "_ref"))
    assert len(merged) == len(reference) == len(preds)
    assert np.max(np.abs(merged["probability"] - merged["probability_ref"])) <= TOLERANCE
    assert (merged["risk_category"] == merged["risk_category_ref"]).all()


@pytest.mark.parametrize("edition,source,count", [(93, "backtest", 26783), (94, "live", 28101)])
def test_matches_logged_predictions_of_model_1_1_0(service, edition, source, count):
    log_path = config.PREDICTION_LOG_PATH
    if not log_path.exists():
        pytest.skip("prediction log not present")
    log = pd.read_csv(log_path)
    log = log[(log["model_version"] == "1.1.0") & (log["source"] == source) & (log["CatEdition"] == edition)]
    log = log.drop_duplicates(config.GROUP_KEYS, keep="last")
    _, preds = service.score_edition(edition)
    merged = preds.merge(log, on=config.GROUP_KEYS, suffixes=("", "_log"))
    assert len(merged) == count == len(preds)
    assert np.max(np.abs(merged["probability"] - merged["probability_log"])) <= TOLERANCE
    assert (merged["risk_category"] == merged["risk_category_log"]).all()


def test_matches_bundle_reference_probabilities(service):
    _, preds = service.score_edition(93)
    reference = np.sort(np.asarray(service.bundle["reference_probabilities"]))
    assert np.max(np.abs(np.sort(preds["probability"].to_numpy()) - reference)) <= TOLERANCE


def test_single_product_matches_batch(service):
    _, preds = service.score_edition(94)
    for product in preds["ProductKey"].iloc[[0, 100, 5000]]:
        result = service.predict_product(94, int(product))
        batch = preds[preds["ProductKey"] == product].iloc[0]
        assert abs(result.probability - batch["probability"]) <= TOLERANCE
        assert result.risk_band == batch["risk_category"]
        assert result.flagged == (result.risk_band == "High")


def test_stored_feature_row_round_trip(service):
    """A prediction re-scored from its stored JSON feature row gives the same probability."""
    product = int(service.score_edition(93)[1]["ProductKey"].iloc[42])
    original = service.predict_product(93, product)
    again = service.predict_from_features(original.features, 93, product)
    assert abs(original.probability - again.probability) <= TOLERANCE


def test_calibration_formula(service):
    """Displayed probability = expit(a * logit(raw) + b), the documented Platt map."""
    result = service.predict_product(93, int(service.score_edition(93)[1]["ProductKey"].iloc[7]))
    a, b = service.bundle["calibrator"]["a"], service.bundle["calibrator"]["b"]
    raw = np.clip(result.raw_probability, 1e-12, 1 - 1e-12)
    expected = 1 / (1 + np.exp(-(a * np.log(raw / (1 - raw)) + b)))
    assert result.probability == pytest.approx(expected, abs=1e-12)


def test_unknown_product_raises(service):
    with pytest.raises(ProductNotFoundError):
        service.predict_product(94, -1)


def test_explanation_reproduces_probability(service):
    product = int(service.score_edition(94)[1]["ProductKey"].iloc[3])
    prediction, explanation = service.explain_product(94, product)
    assert explanation.probability == pytest.approx(prediction.probability, abs=1e-6)
    total = explanation.base_value + sum(c["contribution"] for c in explanation.contributions)
    assert 1 / (1 + np.exp(-total)) == pytest.approx(prediction.probability, abs=1e-6)
    assert explanation.additivity_error <= 1e-6
    assert len(explanation.contributions) == 20
    assert all(f["contribution"] > 0 for f in explanation.raising)
    assert all(f["contribution"] < 0 for f in explanation.lowering)
    assert explanation.summary


def test_what_if_unchanged_inputs_reproduce_baseline(service):
    product = int(service.score_edition(93)[1]["ProductKey"].iloc[11])
    defaults = service.scenario_defaults(93, product)
    inputs = ScenarioInputs(**{k: defaults[k] for k in ("actuals", "forecast", "price", "actuals_4_weeks_earlier",
                                                         "forecast_4_weeks_earlier", "weeks_listed")})
    baseline, scenario, _ = service.what_if(93, product, inputs)
    assert scenario.probability == pytest.approx(baseline.probability, abs=TOLERANCE)


def test_what_if_changes_prediction_through_model(service):
    product = int(service.score_edition(94)[1]["ProductKey"].iloc[20])
    defaults = service.scenario_defaults(94, product)
    baseline, scenario, explanation = service.what_if(
        94, product, ScenarioInputs(actuals=0.0, forecast=defaults["forecast"]), explain=True)
    assert scenario.features["zero_actuals"] == 1
    assert scenario.probability != baseline.probability
    assert explanation is not None and explanation.probability == pytest.approx(scenario.probability, abs=1e-6)


def test_what_if_rejects_invalid_input(service):
    product = int(service.score_edition(94)[1]["ProductKey"].iloc[20])
    with pytest.raises(ScenarioError):
        service.what_if(94, product, ScenarioInputs(actuals=-5))
    with pytest.raises(ScenarioError):
        service.what_if(94, product, ScenarioInputs(weeks_listed=99))
