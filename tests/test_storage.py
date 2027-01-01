from src.probe import CheckResult
from src.storage import (
    get_recent_failures,
    get_service_summaries,
    init_db,
    record_checks,
)


def check(name, minute, is_up, latency, status=None, error=None):
    return CheckResult(
        service_name=name,
        checked_at=f"2024-01-01T00:{minute:02d}:00.000+00:00",
        check_type="http",
        is_up=is_up,
        http_status=status,
        latency_ms=latency,
        error=error,
    )


def test_empty_db_returns_empty_list(tmp_path):
    db = tmp_path / "checks.db"
    init_db(db)

    assert get_service_summaries(db) == []
    assert get_recent_failures(db) == []


def test_mixed_rows_match_hand_calculated_values(tmp_path):
    db = tmp_path / "checks.db"
    init_db(db)
    record_checks(
        db,
        [
            # alpha: 2 UP of 4 -> 50.00%. Latencies 100, 200, 300 (one NULL):
            # avg = 600 / 3 = 200.0, max = 300.
            check("alpha", 1, True, 100.0, 200),
            check("alpha", 2, True, 200.0, 200),
            check("alpha", 3, False, None, error="timed out"),
            check("alpha", 4, False, 300.0, 500, "unexpected status 500"),
            # beta: 1 UP of 3 -> 33.33%. Only one latency: avg = max = 10.
            check("beta", 1, True, 10.0, 200),
            check("beta", 2, False, None, error="connection refused"),
            check("beta", 3, False, None, error="connection refused"),
        ],
    )

    by_name = {s["service_name"]: s for s in get_service_summaries(db)}

    alpha = by_name["alpha"]
    assert alpha["total_checks"] == 4
    assert alpha["up_checks"] == 2
    assert alpha["failed_checks"] == 2
    assert alpha["uptime_pct"] == 50.0
    assert alpha["avg_latency_ms"] == 200.0
    assert alpha["max_latency_ms"] == 300.0
    assert alpha["latest_is_up"] is False

    beta = by_name["beta"]
    assert beta["total_checks"] == 3
    assert beta["uptime_pct"] == 33.33
    assert beta["avg_latency_ms"] == 10.0
    assert beta["max_latency_ms"] == 10.0


def test_summaries_are_sorted_by_service_name(tmp_path):
    db = tmp_path / "checks.db"
    init_db(db)
    record_checks(db, [check("zeta", 1, True, 1.0), check("alpha", 1, True, 1.0)])

    assert [s["service_name"] for s in get_service_summaries(db)] == ["alpha", "zeta"]


def test_zero_up_checks_has_zero_uptime_and_no_latency(tmp_path):
    db = tmp_path / "checks.db"
    init_db(db)
    record_checks(
        db,
        [
            check("down", 1, False, None, error="connection refused"),
            check("down", 2, False, None, error="connection refused"),
        ],
    )

    (summary,) = get_service_summaries(db)

    assert summary["up_checks"] == 0
    assert summary["failed_checks"] == 2
    assert summary["uptime_pct"] == 0.0
    assert summary["avg_latency_ms"] is None
    assert summary["max_latency_ms"] is None


def test_recent_failures_newest_first(tmp_path):
    db = tmp_path / "checks.db"
    init_db(db)
    record_checks(
        db,
        [
            check("svc", 1, False, None, error="first"),
            check("svc", 2, True, 5.0),
            check("svc", 3, False, None, error="third"),
        ],
    )

    failures = get_recent_failures(db, limit=10)

    assert [f["error"] for f in failures] == ["third", "first"]
    assert get_recent_failures(db, limit=1)[0]["error"] == "third"
