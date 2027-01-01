"""SQLite storage for check results."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    service_name TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    check_type TEXT NOT NULL,
    is_up INTEGER NOT NULL CHECK (is_up IN (0, 1)),
    http_status INTEGER NULL,
    latency_ms REAL NULL,
    error TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_checks_service_checked_at
    ON checks (service_name, checked_at);
"""


@contextmanager
def connect(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, always close."""
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path) -> None:
    """Create the database file, parent directories and schema if missing."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
