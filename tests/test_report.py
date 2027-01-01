import re
from datetime import datetime, timedelta, timezone

from src.report import generate_html_report

PAYLOAD = "<script>alert(1)</script>"


def summary(name, **overrides):
    data = {
        "service_name": name,
        "check_type": "http",
        "total_checks": 4,
        "up_checks": 2,
        "failed_checks": 2,
        "uptime_pct": 50.0,
        "avg_latency_ms": 200.0,
        "max_latency_ms": 300.0,
        "latest_is_up": True,
        "latest_checked_at": "2024-01-01T00:04:00.000+00:00",
        "last_down_at": None,
    }
    data.update(overrides)
    return data


def test_html_file_is_created(tmp_path):
    out = tmp_path / "nested" / "report.html"

    returned = generate_html_report([summary("api")], [], out, "last 24h")

    assert returned == out
    assert out.is_file()
    content = out.read_text(encoding="utf-8")
    assert content.startswith("<!DOCTYPE html>")
    assert "api" in content
    assert "50.00%" in content
    assert "last 24h" in content


def test_html_includes_utc_generated_timestamp(tmp_path):
    out = tmp_path / "report.html"
    before = datetime.now(timezone.utc).replace(microsecond=0)

    generate_html_report([summary("api")], [], out, "all time")

    after = datetime.now(timezone.utc)
    match = re.search(
        r"Generated at (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) UTC",
        out.read_text(encoding="utf-8"),
    )
    assert match
    stamp = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone.utc
    )
    assert before <= stamp <= after + timedelta(seconds=1)


def test_script_tag_in_service_name_is_escaped(tmp_path):
    out = tmp_path / "report.html"
    failures = [
        {
            "service_name": PAYLOAD,
            "checked_at": "2024-01-01T00:03:00.000+00:00",
            "check_type": "http",
            "http_status": 500,
            "latency_ms": 12.0,
            "error": PAYLOAD,
        }
    ]

    generate_html_report([summary(PAYLOAD)], failures, out, PAYLOAD)

    content = out.read_text(encoding="utf-8")
    assert "<script" not in content
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content


def test_empty_report_has_placeholders(tmp_path):
    out = tmp_path / "report.html"

    generate_html_report([], [], out, "all time")

    content = out.read_text(encoding="utf-8")
    assert "No checks recorded." in content
    assert "No recent failures." in content
