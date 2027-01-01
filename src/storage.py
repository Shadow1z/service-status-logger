"""SQLite storage for check results."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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


_INSERT = """
INSERT INTO checks
    (service_name, checked_at, check_type, is_up, http_status, latency_ms, error)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""


def _row(result: Any) -> tuple:
    return (
        result.service_name,
        result.checked_at,
        result.check_type,
        1 if result.is_up else 0,
        result.http_status,
        result.latency_ms,
        result.error,
    )


def record_check(db_path: str | Path, result: Any) -> None:
    """Insert one check result."""
    with connect(db_path) as conn:
        conn.execute(_INSERT, _row(result))


def record_checks(db_path: str | Path, results: Iterable[Any]) -> None:
    """Insert several check results in a single transaction."""
    rows = [_row(r) for r in results]
    if not rows:
        return
    with connect(db_path) as conn:
        conn.executemany(_INSERT, rows)


_SUMMARY_SQL = """
WITH w AS (
    SELECT * FROM checks WHERE (? IS NULL OR checked_at >= ?)
)
SELECT
    s.service_name AS service_name,
    (SELECT l.check_type FROM w l WHERE l.service_name = s.service_name
        ORDER BY l.checked_at DESC, l.id DESC LIMIT 1) AS check_type,
    COUNT(*) AS total_checks,
    SUM(s.is_up) AS up_checks,
    AVG(s.latency_ms) AS avg_latency_ms,
    MAX(s.latency_ms) AS max_latency_ms,
    (SELECT l.is_up FROM w l WHERE l.service_name = s.service_name
        ORDER BY l.checked_at DESC, l.id DESC LIMIT 1) AS latest_is_up,
    MAX(s.checked_at) AS latest_checked_at,
    MAX(CASE WHEN s.is_up = 0 THEN s.checked_at END) AS last_down_at
FROM w s
GROUP BY s.service_name
ORDER BY s.service_name
"""


def get_service_summaries(
    db_path: str | Path, window_hours: float | None = None
) -> list[dict[str, Any]]:
    """Return one summary per service that has checks in the window.

    Services with no stored checks (for example, newly added to the
    configuration) are absent. Services removed from the configuration
    still appear while they have stored history.
    """
    cutoff: str | None = None
    if window_hours is not None:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(hours=window_hours)
        ).isoformat(timespec="milliseconds")
    with connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(_SUMMARY_SQL, (cutoff, cutoff)).fetchall()
    summaries: list[dict[str, Any]] = []
    for row in rows:
        total = row["total_checks"]
        up = row["up_checks"] or 0
        latest = row["latest_is_up"]
        summaries.append(
            {
                "service_name": row["service_name"],
                "check_type": row["check_type"],
                "total_checks": total,
                "up_checks": up,
                "failed_checks": total - up,
                "uptime_pct": round(up * 100.0 / total, 2) if total else None,
                "avg_latency_ms": (
                    round(row["avg_latency_ms"], 3)
                    if row["avg_latency_ms"] is not None
                    else None
                ),
                "max_latency_ms": row["max_latency_ms"],
                "latest_is_up": None if latest is None else bool(latest),
                "latest_checked_at": row["latest_checked_at"],
                "last_down_at": row["last_down_at"],
            }
        )
    return summaries


def get_recent_failures(db_path: str | Path, limit: int = 10) -> list[dict[str, Any]]:
    """Return the most recent failed checks, newest first."""
    if limit <= 0:
        return []
    with connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT service_name, checked_at, check_type, http_status, latency_ms, error "
            "FROM checks WHERE is_up = 0 "
            "ORDER BY checked_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
