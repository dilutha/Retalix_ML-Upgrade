"""Catalogue explorer, product detail and executive dashboard."""
import pytest

from .conftest import SAMPLE_PRODUCTS, auth

pytestmark = pytest.mark.db


def test_editions_report_censored_edition_without_rate(client):
    editions = {e["edition_number"]: e for e in client.get("/api/v1/catalogues", headers=auth("viewer")).json()}
    assert editions[94]["label_status"] == "censored"
    assert editions[94]["discontinued_count"] is None and editions[94]["discontinuation_rate"] is None
    assert editions[93]["label_status"] == "final" and 0 < editions[93]["discontinuation_rate"] < 1
    assert editions[93]["has_predictions"] and editions[94]["has_predictions"]


def test_lookups(client, seeded):
    body = client.get("/api/v1/catalogues/lookups", headers=auth("viewer")).json()
    assert body["editions"] == [93, 94]
    assert set(body["hierarchy_level2"]) == set(seeded["products"]["HierarchyLevel2"].astype(int))


def test_product_listing_paginates(client):
    first = client.get("/api/v1/products", params={"page_size": 10}, headers=auth("viewer")).json()
    second = client.get("/api/v1/products", params={"page_size": 10, "page": 2}, headers=auth("viewer")).json()
    assert first["total"] == second["total"] >= SAMPLE_PRODUCTS
    assert len(first["items"]) == 10
    keys = lambda page: {(i["edition_number"], i["product_key"]) for i in page["items"]}
    assert not keys(first) & keys(second)


@pytest.mark.parametrize("params,check", [
    ({"edition": 94}, lambda i: i["edition_number"] == 94),
    ({"edition": 94, "discontinued": "unknown"}, lambda i: i["discontinued"] is None),
    ({"edition": 93, "discontinued": "discontinued"}, lambda i: i["discontinued"] is True),
    ({"risk_band": "High"}, lambda i: i["risk_band"] == "High"),
    ({"season": "autumn_winter"}, lambda i: i["season"] == "autumn_winter"),
    ({"review_status": "none"}, lambda i: i["review_status"] is None),
])
def test_product_filters(client, params, check):
    body = client.get("/api/v1/products", params={**params, "page_size": 200}, headers=auth("viewer")).json()
    assert body["items"] and all(check(i) for i in body["items"])


def test_filter_by_supplier_and_department(client, seeded):
    product = seeded["products"].iloc[0]
    for key, value in (("supplier", product.Supplier), ("hierarchy_level2", product.HierarchyLevel2),
                       ("hierarchy_level1", product.HierarchyLevel1), ("product_key", product.ProductKey)):
        items = client.get("/api/v1/products", params={key: int(value), "page_size": 200},
                           headers=auth("viewer")).json()["items"]
        field = {"supplier": "supplier_id"}.get(key, key)
        assert items and all(i[field] == int(value) for i in items)


def test_sort_by_probability(client):
    items = client.get("/api/v1/products", params={"edition": 94, "sort": "probability", "order": "desc",
                                                   "page_size": 50}, headers=auth("viewer")).json()["items"]
    probabilities = [i["probability"] for i in items]
    assert probabilities == sorted(probabilities, reverse=True)


@pytest.mark.parametrize("params", [{"page_size": 500}, {"page": 0}, {"risk_band": "Extreme"}, {"sort": "secret"}])
def test_invalid_query_parameters(client, params):
    assert client.get("/api/v1/products", params=params, headers=auth("viewer")).status_code == 422


def test_product_detail_has_history_series_and_prediction(client, scored_products):
    product = int(scored_products[scored_products["edition_number"] == 94]["product_key"].iloc[0])
    body = client.get(f"/api/v1/products/{product}", headers=auth("viewer")).json()
    assert body["selected_edition"] == 94 and body["horizon"] == 13
    edition = next(e for e in body["editions"] if e["edition_number"] == 94)
    assert edition["discontinued"] is None and edition["label_status"] == "censored"
    assert len(edition["weekly"]) == edition["last_week"] - edition["first_week"] + 1
    assert all(p["used_for_prediction"] == (p["week"] <= -13) for p in edition["weekly"])
    prediction = next(p for p in body["predictions"] if p["edition_number"] == 94)
    assert prediction["model_version"] == "1.1.0" and 0 <= prediction["rank_percentile"] <= 1


def test_unknown_product_is_404(client):
    assert client.get("/api/v1/products/999999999", headers=auth("viewer")).status_code == 404


def test_dashboard_figures_come_from_database(client, database):
    from sqlalchemy import text

    body = client.get("/api/v1/dashboard/overview", headers=auth("viewer")).json()
    with database.connect() as conn:
        high = conn.execute(text("select count(*) from product_predictions where edition_number = 94 and is_current "
                                 "and risk_band = 'High'")).scalar()
        total = conn.execute(text("select count(*) from product_predictions where edition_number = 94 "
                                  "and is_current")).scalar()
    assert body["edition_number"] == 94 and body["edition_label_status"] == "censored"
    assert body["risk"]["high"] == high == body["model_flagged"]
    assert body["risk"]["total"] == total == sum(b["count"] for b in body["probability_histogram"])
    assert sum(d["products"] for d in body["departments"]) == total
    assert body["model_health"]["model_version"] == "1.1.0"
    assert body["model_health"]["labels_available"] is False
    assert all(d["actual_rate"] is None for d in body["departments"])  # censored: no actual outcomes


def test_dashboard_for_labelled_edition_has_actual_rates(client):
    body = client.get("/api/v1/dashboard/overview", params={"edition": 93}, headers=auth("viewer")).json()
    assert body["model_health"]["labels_available"] is True
    assert any(d["actual_rate"] is not None for d in body["departments"])
