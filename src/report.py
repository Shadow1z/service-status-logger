"""Render service summaries as plain text and as a standalone HTML page."""
from __future__ import annotations

import html
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NA = "N/A"
MISSING = "--"


def _latency(value: Any) -> str:
    if value is None:
        return NA
    return f"{value:.1f} ms"


def _uptime(value: Any) -> str:
    if value is None:
        return NA
    return f"{value:.2f}%"


def _state(value: Any) -> str:
    if value is None:
        return NA
    return "UP" if value else "DOWN"


def _text(value: Any) -> str:
    if value is None or value == "":
        return MISSING
    return str(value)


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells: Sequence[str]) -> str:
        return "  ".join(c.ljust(widths[i]) for i, c in enumerate(cells)).rstrip()

    out = [line(headers), "  ".join("-" * w for w in widths)]
    out.extend(line(r) for r in rows)
    return "\n".join(out)


def format_cli_summary(
    summaries: Sequence[dict[str, Any]], recent_failures: Sequence[dict[str, Any]]
) -> str:
    """Return an aligned plain-text report of summaries and recent failures."""
    parts: list[str] = []
    if summaries:
        rows = [
            [
                _text(s.get("service_name")),
                _state(s.get("latest_is_up")),
                _uptime(s.get("uptime_pct")),
                _latency(s.get("avg_latency_ms")),
                _latency(s.get("max_latency_ms")),
                _text(s.get("failed_checks")),
                _text(s.get("total_checks")),
            ]
            for s in summaries
        ]
        parts.append(
            _table(
                ["SERVICE", "STATUS", "UPTIME", "AVG", "MAX", "FAILED", "CHECKS"], rows
            )
        )
    else:
        parts.append("No checks recorded.")

    parts.append("")
    parts.append("Recent failures")
    if recent_failures:
        rows = [
            [
                _text(f.get("checked_at")),
                _text(f.get("service_name")),
                _text(f.get("http_status")),
                _latency(f.get("latency_ms")),
                _text(f.get("error")),
            ]
            for f in recent_failures
        ]
        parts.append(_table(["TIME", "SERVICE", "HTTP", "LATENCY", "ERROR"], rows))
    else:
        parts.append("None")
    return "\n".join(parts)


_CSS = """
body{font-family:system-ui,-apple-system,"Segoe UI",Arial,sans-serif;margin:0;padding:2rem;background:#f6f7f9;color:#1d2330}
main{max-width:64rem;margin:0 auto}
h1{font-size:1.5rem;margin:0 0 .25rem}
h2{font-size:1.1rem;margin:2rem 0 .5rem}
p.meta{margin:0;color:#5b6475;font-size:.9rem}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #dde1e8}
th,td{padding:.5rem .75rem;text-align:left;border-bottom:1px solid #e9ecf1;font-size:.9rem;vertical-align:top}
th{background:#eef0f4;font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums}
th.num{text-align:right}
.badge{display:inline-block;padding:.1rem .55rem;border-radius:.75rem;font-size:.75rem;font-weight:700;color:#fff}
.up{background:#1f8a4c}
.down{background:#c53030}
.na{background:#7a8294}
footer{margin-top:2rem;color:#5b6475;font-size:.85rem}
""".strip()


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _badge(value: Any) -> str:
    label = _state(value)
    css = {"UP": "up", "DOWN": "down"}.get(label, "na")
    return f'<span class="badge {css}">{_e(label)}</span>'


def generate_html_report(
    summaries: Sequence[dict[str, Any]],
    recent_failures: Sequence[dict[str, Any]],
    output_path: str | Path,
    window_label: str,
) -> Path:
    """Write a standalone HTML report to output_path and return the path."""
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    if summaries:
        service_rows = "\n".join(
            "<tr>"
            f"<td>{_e(_text(s.get('service_name')))}</td>"
            f"<td>{_badge(s.get('latest_is_up'))}</td>"
            f"<td class=\"num\">{_e(_uptime(s.get('uptime_pct')))}</td>"
            f"<td class=\"num\">{_e(_latency(s.get('avg_latency_ms')))}</td>"
            f"<td class=\"num\">{_e(_latency(s.get('max_latency_ms')))}</td>"
            f"<td class=\"num\">{_e(_text(s.get('failed_checks')))}</td>"
            f"<td class=\"num\">{_e(_text(s.get('total_checks')))}</td>"
            "</tr>"
            for s in summaries
        )
        services_html = (
            "<table>\n<thead><tr><th scope=\"col\">Service</th>"
            "<th scope=\"col\">Status</th>"
            "<th scope=\"col\" class=\"num\">Uptime</th>"
            "<th scope=\"col\" class=\"num\">Avg latency</th>"
            "<th scope=\"col\" class=\"num\">Max latency</th>"
            "<th scope=\"col\" class=\"num\">Failed</th>"
            "<th scope=\"col\" class=\"num\">Checks</th></tr></thead>\n"
            f"<tbody>\n{service_rows}\n</tbody>\n</table>"
        )
    else:
        services_html = "<p>No checks recorded.</p>"

    if recent_failures:
        failure_rows = "\n".join(
            "<tr>"
            f"<td>{_e(_text(f.get('checked_at')))}</td>"
            f"<td>{_e(_text(f.get('service_name')))}</td>"
            f"<td>{_e(_text(f.get('http_status')))}</td>"
            f"<td>{_e(_latency(f.get('latency_ms')))}</td>"
            f"<td>{_e(_text(f.get('error')))}</td>"
            "</tr>"
            for f in recent_failures
        )
        failures_html = (
            "<table>\n<thead><tr><th scope=\"col\">Time</th>"
            "<th scope=\"col\">Service</th><th scope=\"col\">HTTP</th>"
            "<th scope=\"col\">Latency</th><th scope=\"col\">Error</th></tr></thead>\n"
            f"<tbody>\n{failure_rows}\n</tbody>\n</table>"
        )
    else:
        failures_html = "<p>No recent failures.</p>"

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Service status report</title>
<style>
{_CSS}
</style>
</head>
<body>
<main>
<header>
<h1>Service status report</h1>
<p class="meta">Window: {_e(window_label)}</p>
</header>
<section>
<h2>Services</h2>
{services_html}
</section>
<section>
<h2>Recent failures</h2>
{failures_html}
</section>
<footer>Generated at {_e(generated)} UTC</footer>
</main>
</body>
</html>
"""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    return path
