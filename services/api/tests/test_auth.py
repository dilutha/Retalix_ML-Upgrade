"""Authentication: the API trusts only verified Supabase JWTs and the role stored in the database."""
import pytest

from .conftest import USERS, auth, make_token

pytestmark = pytest.mark.db


def test_health_is_public(client):
    assert client.get("/health").json()["status"] == "ok"


def test_ready_reports_database_and_model(client):
    body = client.get("/ready").json()
    assert body["checks"] == {"database": "ok", "model": "ok"}
    assert body["model_version"] == "1.1.0"


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer not-a-jwt"}])
def test_missing_or_malformed_token_is_rejected(client, headers):
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_token_signed_with_wrong_secret_is_rejected(client):
    token = make_token("admin", secret="another-secret-that-is-long-enough-0123456789")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_expired_token_is_rejected(client):
    token = make_token("admin", expires_in=-120)
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "expired" in response.json()["error"]["message"].lower()


@pytest.mark.parametrize("kwargs", [{"aud": "something-else"}, {"role": "anon"}, {"role": "service_role"}])
def test_wrong_audience_or_non_user_role_is_rejected(client, kwargs):
    token = make_token("admin", **kwargs)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_valid_token_for_unknown_user_is_forbidden(client):
    token = make_token("admin", sub="00000000-0000-4000-8000-0000000000ff")
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def test_deactivated_user_is_forbidden(client):
    assert client.get("/api/v1/auth/me", headers=auth("inactive")).status_code == 403


@pytest.mark.parametrize("user,role", [("admin", "admin"), ("planner", "planner"), ("analyst", "analyst"),
                                       ("viewer", "viewer")])
def test_me_returns_database_role_and_permissions(client, user, role):
    body = client.get("/api/v1/auth/me", headers=auth(user)).json()
    assert body["id"] == str(USERS[user])
    assert body["role"] == role
    assert ("reviews:write" in body["permissions"]) == (role in ("admin", "planner"))
    assert ("admin:users" in body["permissions"]) == (role == "admin")


def test_role_claim_in_token_cannot_escalate(client):
    """Extra claims are ignored: the role always comes from user_roles."""
    import time

    import jwt

    from .conftest import JWT_SECRET

    now = int(time.time())
    token = jwt.encode({"sub": str(USERS["viewer"]), "aud": "authenticated", "role": "authenticated",
                        "app_role": "admin", "user_role": "admin", "exp": now + 600}, JWT_SECRET, algorithm="HS256")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/auth/me", headers=headers).json()["role"] == "viewer"
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403


def test_error_responses_do_not_leak_internals(client):
    response = client.get("/api/v1/products/abc", headers=auth("viewer"))
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"} and body["error"]["code"] == "validation_error"
    assert "Traceback" not in response.text and "psycopg" not in response.text
    assert response.headers["x-request-id"]
