"""The SQLAlchemy models must match the database produced by the Supabase migrations."""
import pytest
from sqlalchemy import inspect

from retalix_api.database.models import Base

pytestmark = pytest.mark.db


def test_every_model_column_exists_with_matching_nullability(database):
    inspector = inspect(database)
    tables = set(inspector.get_table_names(schema="public"))
    for table in Base.metadata.sorted_tables:
        assert table.name in tables, f"{table.name} missing from migrations"
        db_columns = {c["name"]: c for c in inspector.get_columns(table.name, schema="public")}
        for column in table.columns:
            assert column.name in db_columns, f"{table.name}.{column.name} missing from migrations"
        assert set(db_columns) == {c.name for c in table.columns}, f"{table.name} has unmapped columns"


def test_all_public_tables_have_rls_enabled(database):
    from sqlalchemy import text

    with database.connect() as conn:
        rows = conn.execute(text("select relname from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                                 "where n.nspname = 'public' and c.relkind = 'r' and not c.relrowsecurity")).all()
    assert rows == []
