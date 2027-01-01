"""Command-line interface: check, watch, summary and report."""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from collections.abc import Sequence

from .config import ConfigError, load_services
from .probe import CheckResult, run_probe
from .report import MISSING, NA, format_cli_summary, generate_html_report
from .storage import (
    get_recent_failures,
    get_service_summaries,
    init_db,
    record_checks,
)

DEFAULT_CONFIG = "config/services.json"
DEFAULT_DB = "status.db"
DEFAULT_OUTPUT = "report.html"
RECENT_FAILURE_LIMIT = 10


def _positive(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid number: {value!r}") from None
    if not number > 0 or number == float("inf"):
        raise argparse.ArgumentTypeError("must be a positive number")
    return number


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.cli", description="Probe services and record their status."
    )
    parser.add_argument(
        "--config", default=DEFAULT_CONFIG, help=f"services file (default: {DEFAULT_CONFIG})"
    )
    parser.add_argument(
        "--db", default=DEFAULT_DB, help=f"SQLite database (default: {DEFAULT_DB})"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="run all checks once and store the results")

    watch = sub.add_parser("watch", help="run checks repeatedly until interrupted")
    watch.add_argument(
        "--interval",
        type=_positive,
        default=60.0,
        metavar="SECONDS",
        help="seconds between check rounds (default: 60)",
    )

    summary = sub.add_parser("summary", help="print a summary of stored checks")
    summary.add_argument(
        "--window", type=_positive, metavar="HOURS", help="only include the last HOURS hours"
    )

    report = sub.add_parser("report", help="write a standalone HTML report")
    report.add_argument(
        "--window", type=_positive, metavar="HOURS", help="only include the last HOURS hours"
    )
    report.add_argument(
        "--output", default=DEFAULT_OUTPUT, help=f"output file (default: {DEFAULT_OUTPUT})"
    )
    return parser


def _format_result(result: CheckResult) -> str:
    state = "UP" if result.is_up else "DOWN"
    status = MISSING if result.http_status is None else str(result.http_status)
    latency = NA if result.latency_ms is None else f"{result.latency_ms:.0f} ms"
    line = f"{result.checked_at}  {state:<4}  {result.service_name}  http={status}  latency={latency}"
    if result.error:
        line += f"  error={result.error}"
    return line


def _run_round(config_path: str, db_path: str) -> None:
    services = load_services(config_path)
    results = [run_probe(service) for service in services]
    record_checks(db_path, results)
    for result in results:
        print(_format_result(result))


def _window_label(window: float | None) -> str:
    if window is None:
        return "all recorded checks"
    hours = f"{window:g}"
    return f"last {hours} hour" + ("" if window == 1 else "s")


def _cmd_check(args: argparse.Namespace) -> int:
    init_db(args.db)
    _run_round(args.config, args.db)
    return 0


def _cmd_watch(args: argparse.Namespace) -> int:
    init_db(args.db)
    load_services(args.config)
    try:
        while True:
            _run_round(args.config, args.db)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


def _cmd_summary(args: argparse.Namespace) -> int:
    init_db(args.db)
    summaries = get_service_summaries(args.db, args.window)
    failures = get_recent_failures(args.db, RECENT_FAILURE_LIMIT)
    print(format_cli_summary(summaries, failures))
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    init_db(args.db)
    summaries = get_service_summaries(args.db, args.window)
    failures = get_recent_failures(args.db, RECENT_FAILURE_LIMIT)
    path = generate_html_report(summaries, failures, args.output, _window_label(args.window))
    print(f"Report written to {path}")
    return 0


_COMMANDS = {
    "check": _cmd_check,
    "watch": _cmd_watch,
    "summary": _cmd_summary,
    "report": _cmd_report,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (sqlite3.Error, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
