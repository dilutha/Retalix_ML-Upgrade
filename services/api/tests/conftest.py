"""Integration test fixtures.

A fresh PostgreSQL database is created for the session, the Supabase auth shim and all migrations are applied,
a sample of real products is ingested with the production ingestion code, the real model is registered and the
sample is batch-scored. Tests then call the API over HTTP (TestClient) with signed Supabase-style JWTs.

TEST_DATABASE_URL must point at a server where the user may create databases (CI: postgres service container;
locally: any throwaway PostgreSQL). The database name gets a `_pytest` suffix and is dropped and recreated.
"""
from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
JWT_SECRET = "test-jwt-secret-for-pytest-only-0123456789abcdef"
BASE_URL = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:54329/retalix")
TEST_DB_URL = BASE_URL.rsplit("/", 1)[0] + "/" + BASE_URL.rsplit("/", 1)[1] + "_pytest"

os.environ.update({"DATABASE_URL": TEST_DB_URL, "SUPABASE_JWT_SECRET": JWT_SECRET, "ENVIRONMENT": "test",
                   "LOAD_MODEL_ON_STARTUP": "false", "LOG_JSON": "false", "LOG_LEVEL": "WARNING"})
os.environ.pop("SUPABASE_URL", None)
os.environ.pop("MLFLOW_TRACKING_URI", None)

import jwt  # noqa: E402
import pandas as pd  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from retalix_api.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

USERS = {
    "admin": uuid.UUID("00000000-0000-4000-8000-000000000001"),
    "planner": uuid.UUID("00000000-0000-4000-8000-000000000002"),
    "planner2": uuid.UUID("00000000-0000-4000-8000-000000000003"),
    "analyst": uuid.UUID("00000000-0000-4000-8000-000000000004"),
    "viewer": uuid.UUID("00000000-0000-4000-8000-000000000005"),
    "inactive": uuid.UUID("00000000-0000-4000-8000-000000000006"),
}
ROLE_OF = {"admin": "admin", "planner": "planner", "planner2": "planner", "analyst": "analyst", "viewer": "viewer",
           "inactive": "planner"}
SAMPLE_PRODUCTS = 120


def _recreate_database() -> None:
    admin_url = TEST_DB_URL.rsplit("/", 1)[0] + "/postgres"
    name = TEST_DB_URL.rsplit("/", 1)[1]
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text(f'drop database if exists "{name}" with (force)'))
        conn.execute(text(f'create database "{name}"'))
    engine.dispose()


def _apply_sql(conn, path: Path) -> None:
    raw = conn.connection.driver_connection
    raw.execute(path.read_text())


def make_token(user: str, *, expires_in: int = 3600, secret: str = JWT_SECRET, aud: str = "authenticated",
               role: str = "authenticated", sub: str | None = None) -> str:
    now = int(time.time())
    claims = {"sub": sub or str(USERS[user]), "aud": aud, "role": role, "email": f"{user}@retalix.test",
              "iat": now, "exp": now + expires_in}
    return jwt.encode(claims, secret, algorithm="HS256")


def auth(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user)}"}


@pytest.fixture(scope="session")
def database():
    _recreate_database()
    engine = create_engine(TEST_DB_URL)
    with engine.begin() as conn:
        _apply_sql(conn, REPO / "supabase" / "tests" / "auth_shim.sql")
        for migration in sorted((REPO / "supabase" / "migrations").glob("*.sql")):
            _apply_sql(conn, migration)
        for name, user_id in USERS.items():
            conn.execute(text("insert into auth.users (id, email, raw_user_meta_data) values (:id, :email, "
                              "cast(:meta as jsonb))"),
                         {"id": user_id, "email": f"{name}@retalix.test",
                          "meta": f'{{"full_name": "{name.title()} User"}}'})
            conn.execute(text("update public.user_roles set role = cast(:r as app_role) where user_id = :id"),
                         {"r": ROLE_OF[name], "id": user_id})
        conn.execute(text("update public.profiles set is_active = false where id = :id"), {"id": USERS["inactive"]})
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def inference():
    from retalix_ml.inference import InferenceService, ModelArtifacts

    return InferenceService(ModelArtifacts.repository_default())


@pytest.fixture(scope="session")
def seeded(database, inference):
    """Sample of real products ingested, model registered and batch-scored, monitoring run."""
    from retalix_api.database.session import get_engine
    from retalix_api.jobs import batch_score, ingest, monitor, registry

    get_engine.cache_clear()
    weekly = inference.weekly
    sample = sorted(weekly.loc[weekly["CatEdition"] == 94, "ProductKey"].drop_duplicates()
                    .sample(SAMPLE_PRODUCTS, random_state=7))
    sample += sorted(weekly.loc[weekly["CatEdition"] == 93, "ProductKey"].drop_duplicates()
                     .sample(SAMPLE_PRODUCTS, random_state=7))
    subset = weekly[weekly["ProductKey"].isin(set(sample))].copy()
    products = subset.drop_duplicates("ProductKey")[["ProductKey", "Supplier", "HierarchyLevel1", "HierarchyLevel2",
                                                     "DIorDOM", "Seasonal"]]
    with get_engine().begin() as conn:
        ingest.load_frames(conn, subset, products)
        registry.upsert_model(conn, inference, stage="production", approval=registry.BASELINE_APPROVAL)
    batch_score.score(inference, [93, 94], allow_missing=True)
    monitor.monitor_edition(inference, 93, triggered_by="pytest")
    monitor.monitor_edition(inference, 94, triggered_by="pytest")
    return {"subset": subset, "products": products}


@pytest.fixture(scope="session")
def client(seeded, inference):
    from fastapi.testclient import TestClient

    from retalix_api.main import create_app
    from retalix_api.services.model_provider import provider

    provider.set_service(inference)
    with TestClient(create_app(get_settings())) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def scored_products(client, database) -> pd.DataFrame:
    with database.connect() as conn:
        return pd.read_sql(text("select id, edition_number, product_key, probability, risk_band, flagged "
                                "from product_predictions where is_current order by probability desc"), conn)
