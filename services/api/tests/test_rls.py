"""Row Level Security and database integrity rules, exercised directly in PostgreSQL.

These tests use the same mechanism as the API (`set local role authenticated` + request.jwt.claims), so they
prove what a client holding a valid token could and could not do even if it bypassed the API.
"""
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from .conftest import USERS

pytestmark = pytest.mark.db


def as_user(conn, user: str | None):
    conn.execute(text("set local role authenticated"))
    claims = {"sub": str(USERS[user]), "role": "authenticated"} if user else {"role": "anon"}
    conn.execute(text("select set_config('request.jwt.claims', :c, true)"), {"c": json.dumps(claims)})


def run_as(database, user, sql, params=None):
    with database.connect() as conn:
        trans = conn.begin()
        try:
            as_user(conn, user)
            result = conn.execute(text(sql), params or {})
            rows = result.fetchall() if result.returns_rows else result.rowcount
            trans.commit()
            return rows
        except Exception:
            trans.rollback()
            raise


def a_prediction(database, edition=94):
    with database.connect() as conn:
        return conn.execute(text("select p.id, p.edition_number, p.product_key from product_predictions p "
                                 "left join planner_reviews r on r.edition_number = p.edition_number "
                                 "and r.product_key = p.product_key where p.is_current and r.id is null "
                                 "and p.edition_number = :e order by p.id limit 1"), {"e": edition}).one()


def test_anon_role_has_no_table_access(seeded, database):
    with pytest.raises(ProgrammingError):
        with database.connect() as conn, conn.begin():
            conn.execute(text("set local role anon"))
            conn.execute(text("select count(*) from products"))


def test_every_role_reads_catalogue(seeded, database):
    for user in ("viewer", "analyst", "planner", "admin"):
        assert run_as(database, user, "select count(*) from product_predictions")[0][0] > 0


def test_deactivated_user_reads_nothing(seeded, database):
    assert run_as(database, "inactive", "select count(*) from products")[0][0] == 0


def test_unknown_user_reads_nothing(seeded, database):
    with database.connect() as conn, conn.begin():
        conn.execute(text("set local role authenticated"))
        conn.execute(text("select set_config('request.jwt.claims', :c, true)"),
                     {"c": json.dumps({"sub": "00000000-0000-4000-8000-0000000000ee", "role": "authenticated"})})
        assert conn.execute(text("select count(*) from product_predictions")).scalar() == 0


def test_viewer_cannot_read_evaluations_or_drift(seeded, database):
    assert run_as(database, "viewer", "select count(*) from model_evaluations")[0][0] == 0
    assert run_as(database, "viewer", "select count(*) from drift_metrics")[0][0] == 0
    assert run_as(database, "analyst", "select count(*) from model_evaluations")[0][0] > 0


def test_viewer_and_analyst_cannot_create_reviews(seeded, database):
    pid, edition, product = a_prediction(database)
    for user in ("viewer", "analyst"):
        with pytest.raises(DBAPIError) as err:
            run_as(database, user, "insert into planner_reviews (edition_number, product_key, prediction_id, "
                                   "created_by) values (:e, :p, :pid, :u)",
                   {"e": edition, "p": product, "pid": pid, "u": USERS[user]})
        assert err.value.orig.sqlstate == "42501"


def test_planner_cannot_impersonate_creator(seeded, database):
    pid, edition, product = a_prediction(database)
    with pytest.raises(DBAPIError):
        run_as(database, "planner", "insert into planner_reviews (edition_number, product_key, prediction_id, "
                                    "created_by) values (:e, :p, :pid, :u)",
               {"e": edition, "p": product, "pid": pid, "u": USERS["planner2"]})


def test_planner_cannot_change_prediction_snapshot_columns(seeded, database):
    """Column privileges: is_override / prediction_id are not updatable by users."""
    with pytest.raises(DBAPIError) as err:
        run_as(database, "planner", "update planner_reviews set is_override = true")
    assert err.value.orig.sqlstate == "42501"


def test_users_cannot_write_predictions(seeded, database):
    for user in ("planner", "admin"):
        with pytest.raises(DBAPIError):
            run_as(database, user, "update product_predictions set probability = 0.01")


def test_audit_log_admin_only_and_immutable(seeded, database):
    assert run_as(database, "planner", "select count(*) from audit_logs")[0][0] == 0
    with database.connect() as conn:
        assert conn.execute(text("select count(*) from audit_logs")).scalar() > 0
    with pytest.raises(DBAPIError):
        with database.begin() as conn:
            conn.execute(text("delete from audit_logs"))


def test_only_admin_changes_roles(seeded, database):
    """Non-admins cannot even see other users' role rows; their updates match nothing (RLS filters, no error)."""
    assert run_as(database, "planner", "update user_roles set role = 'admin' where user_id = :u",
                  {"u": USERS["planner"]}) == 0
    with database.connect() as conn:
        role = conn.execute(text("select role from user_roles where user_id = :u"), {"u": USERS["planner"]}).scalar()
    assert role == "planner"
    assert run_as(database, "analyst", "update user_roles set role = 'admin' where user_id = :u",
                  {"u": USERS["viewer"]}) == 0  # row invisible to the analyst -> nothing updated


def test_admin_cannot_remove_own_admin_role(seeded, database):
    with pytest.raises(DBAPIError) as err:
        run_as(database, "admin", "update user_roles set role = 'viewer' where user_id = :u", {"u": USERS["admin"]})
    assert err.value.orig.sqlstate == "42501"


def test_user_cannot_activate_themselves(seeded, database):
    with pytest.raises(DBAPIError):
        run_as(database, "viewer", "update profiles set is_active = false where id = :u", {"u": USERS["viewer"]})


def test_notifications_are_private(seeded, database):
    with database.begin() as conn:
        conn.execute(text("insert into notifications (user_id, kind, title) values (:u, 'model_promoted', 't')"),
                     {"u": USERS["analyst"]})
    assert run_as(database, "viewer", "select count(*) from notifications where user_id = :u",
                  {"u": USERS["analyst"]})[0][0] == 0
    assert run_as(database, "analyst", "select count(*) from notifications where user_id = :u",
                  {"u": USERS["analyst"]})[0][0] >= 1


def test_censored_edition_cannot_store_an_outcome(seeded, database):
    with pytest.raises(DBAPIError) as err:
        with database.begin() as conn:
            conn.execute(text("update product_edition_records set discontinued = true where edition_number = 94"))
    assert err.value.orig.sqlstate == "23514"


def test_censored_edition_cannot_be_a_training_edition(seeded, database):
    with pytest.raises(DBAPIError):
        with database.begin() as conn:
            conn.execute(text("update model_versions set train_editions = array[89, 90, 94]"))


def test_live_monitoring_run_cannot_store_performance(seeded, database):
    with pytest.raises(IntegrityError):
        with database.begin() as conn:
            conn.execute(text("update model_monitoring_runs set performance = '{\"roc_auc\": 0.9}' "
                              "where run_type = 'live'"))


def test_predictions_band_and_flag_are_consistent(seeded, database):
    with database.connect() as conn:
        bad = conn.execute(text("select count(*) from product_predictions where flagged <> (risk_band = 'High')"))
        assert bad.scalar() == 0


def test_only_one_production_model(seeded, database):
    with pytest.raises(IntegrityError):
        with database.begin() as conn:
            conn.execute(text("""insert into model_versions (version, algorithm, horizon, feature_version,
                decision_threshold, medium_floor, feature_columns, train_editions, stage)
                values ('dup', 'x', 13, 'fs', 0.3, 0.1, '[]', array[89], 'production')"""))
