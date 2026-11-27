"""Helpers shared by backend jobs."""
from __future__ import annotations

import argparse
import logging
import math
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import Connection

from ..core.config import get_settings
from ..core.logging import configure_logging

logger = logging.getLogger("retalix_api.jobs")


def setup(description: str) -> argparse.ArgumentParser:
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=False)
    return argparse.ArgumentParser(description=description)


def clean(value: Any) -> Any:
    """NaN -> None so values can be written to PostgreSQL."""
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def copy_rows(conn: Connection, table: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
    """Stream rows into a (usually temporary) table with PostgreSQL COPY."""
    raw = conn.connection.driver_connection
    if raw is None:
        raise RuntimeError("no DBAPI connection available for COPY")
    count = 0
    with raw.cursor() as cursor:
        with cursor.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
                count += 1
    return count
