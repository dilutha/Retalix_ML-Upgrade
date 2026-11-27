"""Planner review workflow end to end: decisions stay separate from ML output and are fully audited."""
import pytest
from sqlalchemy import text

from .conftest import USERS, auth

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def products(scored_products):
    edition94 = scored_products[scored_products["edition_number"] == 94]
    return {"flagged": edition94[edition94["flagged"]].iloc[0], "not_flagged": edition94[~edition94["flagged"]].iloc[0],
            "spare": edition94.iloc[-2]}


def create(client, row, user="planner", **extra):
    return client.post("/api/v1/reviews", json={"edition_number": int(row.edition_number),
                                                "product_key": int(row.product_key), **extra}, headers=auth(user))


def test_viewer_and_analyst_cannot_open_reviews(client, products):
    for user in ("viewer", "analyst"):
        assert create(client, products["spare"], user=user).status_code == 403


def test_full_review_lifecycle(client, database, products):
    row = products["flagged"]
    response = create(client, row, assigned_to=str(USERS["planner2"]), comment="Check supplier exit plans")
    assert response.status_code == 201
    review = response.json()
    assert review["status"] == "pending" and review["prediction_id"] == int(row.id)
    assert review["model_flagged"] is True and review["model_probability"] == pytest.approx(row.probability)
    assert review["assigned_to"] == str(USERS["planner2"]) and review["assignee_name"] == "Planner2 User"
    review_id = review["id"]

    assert create(client, row).status_code == 409  # one review per product-edition

    # Retaining a flagged product contradicts the model: a reason is required.
    response = client.patch(f"/api/v1/reviews/{review_id}", json={"decision": "retain"}, headers=auth("planner2"))
    assert response.status_code == 422 and "override reason" in response.json()["error"]["message"]

    response = client.patch(f"/api/v1/reviews/{review_id}", json={"status": "reviewed"}, headers=auth("planner2"))
    assert response.status_code == 422  # reviewed needs a decision

    response = client.patch(f"/api/v1/reviews/{review_id}",
                            json={"decision": "retain", "override_reason": "New supplier contract signed",
                                  "status": "reviewed", "decision_note": "Keep for one more season"},
                            headers=auth("planner2"))
    assert response.status_code == 200
    body = response.json()
    assert body["is_override"] is True and body["decided_by"] == str(USERS["planner2"])
    assert body["status"] == "reviewed" and body["decided_at"]
    # The ML prediction itself is untouched.
    with database.connect() as conn:
        p = conn.execute(text("select probability, flagged from product_predictions where id = :id"),
                         {"id": int(row.id)}).one()
    assert p.probability == pytest.approx(row.probability) and p.flagged is True

    comment = client.post(f"/api/v1/reviews/{review_id}/comments", json={"comment": "Agreed with category lead"},
                          headers=auth("planner"))
    assert comment.status_code == 201 and comment.json()["actor_name"] == "Planner User"

    history = client.get(f"/api/v1/reviews/{review_id}/history", headers=auth("viewer")).json()
    events = [h["event_type"] for h in history]
    assert events[:2] == ["created", "assigned"]
    assert {"comment", "status_changed", "decision_recorded"} <= set(events)
    decision = next(h for h in history if h["event_type"] == "decision_recorded")
    assert decision["is_override"] is True and decision["actor_id"] == str(USERS["planner2"])

    notifications = client.get("/api/v1/notifications", headers=auth("planner2")).json()
    assert any(n["kind"] == "review_assigned" for n in notifications)
    assert client.post("/api/v1/notifications/read-all", headers=auth("planner2")).json()["updated"] >= 1

    audit = client.get("/api/v1/admin/audit-logs", params={"entity_type": "planner_reviews"},
                       headers=auth("admin")).json()
    assert any(a["entity_id"] == review_id for a in audit["items"])
    assert client.get("/api/v1/admin/audit-logs", headers=auth("planner")).status_code == 403


def test_agreeing_with_model_is_not_an_override(client, products):
    review = create(client, products["not_flagged"]).json()
    body = client.patch(f"/api/v1/reviews/{review['id']}", json={"decision": "retain", "status": "reviewed"},
                        headers=auth("planner")).json()
    assert body["is_override"] is False and body["override_reason"] is None


def test_escalation_notifies_admins(client, products):
    review = create(client, products["spare"]).json()
    client.patch(f"/api/v1/reviews/{review['id']}", json={"status": "escalated"}, headers=auth("planner"))
    assert any(n["kind"] == "review_escalated" for n in client.get("/api/v1/notifications", headers=auth("admin")).json())


def test_cannot_assign_to_viewer(client, products, scored_products):
    row = scored_products[scored_products["edition_number"] == 93].iloc[1]
    assert create(client, row, assigned_to=str(USERS["viewer"])).status_code == 422


def test_queue_filters_and_summary(client):
    mine = client.get("/api/v1/reviews", params={"assigned": "me"}, headers=auth("planner2")).json()
    assert mine["total"] >= 1 and all(r["assigned_to"] == str(USERS["planner2"]) for r in mine["items"])
    overrides = client.get("/api/v1/reviews", params={"override": True}, headers=auth("viewer")).json()
    assert overrides["items"] and all(r["is_override"] for r in overrides["items"])
    summary = client.get("/api/v1/reviews/summary", params={"edition": 94}, headers=auth("viewer")).json()
    assert summary["overrides"] >= 1 and summary["reviewed"] >= 2 and summary["escalated"] >= 1


def test_bulk_queue_high_risk(client, database):
    before = client.get("/api/v1/reviews/summary", params={"edition": 93}, headers=auth("planner")).json()
    response = client.post("/api/v1/reviews/bulk", json={"edition_number": 93, "risk_band": "High", "limit": 5},
                           headers=auth("planner"))
    assert response.status_code == 201 and response.json()["created"] == min(5, before["high_risk_unreviewed"])
    again = client.post("/api/v1/reviews/bulk", json={"edition_number": 93, "risk_band": "High", "limit": 5},
                        headers=auth("planner")).json()["created"]
    after = client.get("/api/v1/reviews/summary", params={"edition": 93}, headers=auth("planner")).json()
    assert after["high_risk_unreviewed"] == before["high_risk_unreviewed"] - 5 - again
    with database.connect() as conn:
        assert conn.execute(text("select count(*) from planner_review_history h join planner_reviews r "
                                 "on r.id = h.review_id where r.edition_number = 93 and h.event_type = 'created'"
                                 )).scalar() >= 5


def test_assignees_are_planners_and_admins(client):
    roles = {a["role"] for a in client.get("/api/v1/reviews/assignees", headers=auth("planner")).json()}
    assert roles <= {"planner", "admin"} and "planner" in roles
