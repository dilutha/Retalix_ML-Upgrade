"""Predictions, explanations and what-if through the API: computed by the Python inference service."""
import math

import pytest

from .conftest import auth

pytestmark = pytest.mark.db
TOL = 1e-9


def test_batch_predictions_match_inference_service(client, scored_products, inference):
    """Stored batch scores equal InferenceService (which is tested for parity with the original code)."""
    for edition in (93, 94):
        _, preds = inference.score_edition(edition)
        stored = scored_products[scored_products["edition_number"] == edition]
        merged = stored.merge(preds, left_on=["edition_number", "product_key"],
                              right_on=["CatEdition", "ProductKey"])
        assert len(merged) == len(stored) > 0
        assert (merged["probability_x"] - merged["probability_y"]).abs().max() <= TOL
        assert (merged["risk_band"] == merged["risk_category"]).all()


def test_risk_explorer_defaults_to_highest_risk_first(client):
    body = client.get("/api/v1/predictions", params={"edition": 94, "page_size": 30}, headers=auth("viewer")).json()
    probabilities = [i["probability"] for i in body["items"]]
    assert probabilities == sorted(probabilities, reverse=True)
    assert all(i["prediction_id"] for i in body["items"])


def test_risk_explorer_band_filter(client):
    items = client.get("/api/v1/predictions", params={"risk_band": "Medium", "page_size": 200},
                       headers=auth("viewer")).json()["items"]
    assert items and {i["risk_band"] for i in items} == {"Medium"}


def test_on_demand_prediction_equals_batch(client, scored_products):
    row = scored_products[scored_products["edition_number"] == 94].iloc[5]
    response = client.post("/api/v1/predictions", json={"edition_number": 94, "product_key": int(row.product_key)},
                           headers=auth("analyst"))
    assert response.status_code == 201
    body = response.json()
    assert abs(body["probability"] - row.probability) <= TOL
    assert body["risk_band"] == row.risk_band and body["flagged"] == bool(row.flagged)
    assert body["model_version"] == "1.1.0" and body["feature_version"].startswith("fs-h13-")
    assert body["source"] == "api" and body["labels_available"] is False and body["actual_outcome"] is None
    assert len(body["features"]) == 20


def test_labelled_edition_prediction_reports_actual_outcome(client, scored_products):
    row = scored_products[scored_products["edition_number"] == 93].iloc[0]
    body = client.get(f"/api/v1/predictions/{int(row.id)}", headers=auth("viewer")).json()
    assert body["labels_available"] is True and body["actual_outcome"] in (True, False)


def test_viewer_cannot_run_predictions(client, scored_products):
    row = scored_products.iloc[0]
    response = client.post("/api/v1/predictions", json={"edition_number": int(row.edition_number),
                                                        "product_key": int(row.product_key)}, headers=auth("viewer"))
    assert response.status_code == 403


def test_prediction_for_unknown_product_is_404(client):
    response = client.post("/api/v1/predictions", json={"edition_number": 94, "product_key": 123456789},
                           headers=auth("analyst"))
    assert response.status_code == 404


def test_predictions_for_product(client, scored_products):
    product = int(scored_products["product_key"].iloc[3])
    body = client.get(f"/api/v1/predictions/product/{product}", headers=auth("viewer")).json()
    assert body and all(p["product_key"] == product and p["source"] != "what_if" for p in body)


def test_explanation_is_shap_and_reproduces_probability(client, scored_products):
    row = scored_products[scored_products["edition_number"] == 94].iloc[10]
    first = client.post("/api/v1/explanations", json={"prediction_id": int(row.id)}, headers=auth("viewer"))
    assert first.status_code == 200
    body = first.json()
    assert body["cached"] is False and body["method"].startswith("shap.PermutationExplainer")
    total = body["base_value"] + sum(c["contribution"] for c in body["contributions"])
    assert 1 / (1 + math.exp(-total)) == pytest.approx(row.probability, abs=1e-6)
    assert body["probability"] == pytest.approx(row.probability, abs=1e-9)
    assert len(body["contributions"]) == 20 and body["additivity_error"] <= 1e-6
    assert all(f["contribution"] > 0 for f in body["raising"])
    assert all(f["contribution"] < 0 for f in body["lowering"])
    assert body["summary"] and body["recommendations"]

    second = client.post("/api/v1/explanations", json={"prediction_id": int(row.id)}, headers=auth("viewer")).json()
    assert second["cached"] is True and second["contributions"] == body["contributions"]
    assert client.get(f"/api/v1/explanations/{int(row.id)}", headers=auth("viewer")).status_code == 200


def test_missing_explanation_is_404(client, scored_products):
    row = scored_products.iloc[-1]
    assert client.get(f"/api/v1/explanations/{int(row.id)}", headers=auth("viewer")).status_code == 404


def test_what_if_defaults_and_unchanged_scenario(client, scored_products):
    row = scored_products[scored_products["edition_number"] == 93].iloc[2]
    params = {"edition_number": 93, "product_key": int(row.product_key)}
    defaults = client.get("/api/v1/what-if/defaults", params=params, headers=auth("planner")).json()
    payload = {**params, **{k: defaults[k] for k in ("actuals", "forecast", "price", "actuals_4_weeks_earlier",
                                                     "forecast_4_weeks_earlier", "weeks_listed")}, "explain": False}
    body = client.post("/api/v1/what-if", json=payload, headers=auth("planner")).json()
    assert body["baseline_probability"] == pytest.approx(row.probability, abs=TOL)
    assert body["probability"] == pytest.approx(row.probability, abs=TOL)
    assert body["delta"] == pytest.approx(0, abs=TOL)


def test_what_if_changes_go_through_the_model(client, scored_products, inference):
    from retalix_ml.inference import ScenarioInputs

    row = scored_products[scored_products["edition_number"] == 94].iloc[8]
    payload = {"edition_number": 94, "product_key": int(row.product_key), "actuals": 0, "explain": True}
    body = client.post("/api/v1/what-if", json=payload, headers=auth("analyst")).json()
    _, expected, _ = inference.what_if(94, int(row.product_key), ScenarioInputs(actuals=0.0))
    assert body["probability"] == pytest.approx(expected.probability, abs=TOL)
    assert body["features"]["zero_actuals"] == 1
    assert body["summary"] and (body["raising"] or body["lowering"])
    stored = client.get(f"/api/v1/predictions/{body['prediction_id']}", headers=auth("viewer")).json()
    assert stored["source"] == "what_if" and stored["probability"] == pytest.approx(body["probability"], abs=TOL)


@pytest.mark.parametrize("payload,code", [({"actuals": -1}, 422), ({"weeks_listed": 30}, 422),
                                          ({"weeks_listed": 20}, 422), ({"price": "abc"}, 422)])
def test_what_if_rejects_invalid_inputs(client, scored_products, payload, code):
    row = scored_products[scored_products["edition_number"] == 94].iloc[0]
    body = {"edition_number": 94, "product_key": int(row.product_key), **payload}
    assert client.post("/api/v1/what-if", json=body, headers=auth("analyst")).status_code == code


def test_viewer_cannot_run_what_if(client, scored_products):
    row = scored_products.iloc[0]
    body = {"edition_number": int(row.edition_number), "product_key": int(row.product_key), "actuals": 1}
    assert client.post("/api/v1/what-if", json=body, headers=auth("viewer")).status_code == 403
