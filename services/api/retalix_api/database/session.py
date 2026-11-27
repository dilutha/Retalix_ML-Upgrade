"""Database engine and sessions.

Two kinds of session:

* `user_session(claims)`: every transaction begins with `set local role authenticated` and the verified JWT
  claims in `request.jwt.claims`, exactly as PostgREST does. Supabase's auth.uid() then returns the caller
  and all RLS policies apply. The hook runs on *every* transaction start, so a commit mid-request cannot
  silently drop back to the privileged login role.
* `service_session()`: the backend's own identity, used only for system-generated ML data (predictions,
  explanations, monitoring, registry sync) and for resolving the caller's role.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from ..core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    url = settings.database_url.get_secret_value()
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        # prepare_threshold=None keeps psycopg compatible with transaction-mode poolers (Supavisor).
        connect_args={"prepare_threshold": None,
                      "options": f"-c statement_timeout={settings.database_statement_timeout_ms}"},
    )


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)


def _apply_rls_context(session: Session, _transaction: Any, connection: Any) -> None:
    claims = session.info.get("jwt_claims")
    if claims is None:
        return
    connection.execute(text("select set_config('request.jwt.claims', :claims, true)"),
                       {"claims": json.dumps(claims)})
    connection.execute(text("set local role authenticated"))


def new_user_session(claims: dict[str, Any]) -> Session:
    session = _session_factory()()
    session.info["jwt_claims"] = {k: claims[k] for k in ("sub", "role", "email", "aud") if k in claims}
    event.listen(session, "after_begin", _apply_rls_context)
    return session


def new_service_session() -> Session:
    return _session_factory()()


@contextmanager
def service_session() -> Iterator[Session]:
    session = new_service_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def user_session(claims: dict[str, Any]) -> Iterator[Session]:
    session = new_user_session(claims)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database() -> bool:
    with get_engine().connect() as conn:
        return conn.execute(text("select 1")).scalar() == 1
