# service-status-logger

A small command-line tool that checks whether HTTP endpoints and TCP ports are up, stores each result in SQLite, and reports uptime and latency.

## 1. Problem & Scope

I wanted a way to see whether my own services were reachable and how they behaved over time, without running a monitoring stack.

**v1.0 includes**

- HTTP checks: a GET request compared against an expected status code (default 200).
- TCP checks: open a connection to a host and port, then close it.
- Per-check timeouts and latency measurement.
- Results stored in a local SQLite file with UTC timestamps.
- `check` (one round), `watch` (repeat on an interval), `summary` (text) and `report` (standalone HTML).
- Optional time window for summaries and reports.
- Config validation with errors that point at the failing field, for example `services[2].port: must be between 1 and 65535`.

**Out of scope**

- Alerting or notifications.
- Authentication, custom headers or request bodies.
- Following redirects. A 3xx response is recorded as-is.
- Multiple hosts, a web server or a live dashboard.
- Data retention or cleanup.

## 2. Architecture

```mermaid
flowchart TD
    CLI["src/cli.py"]
    CFG["src/config.py"]
    PRB["src/probe.py"]
    STO["src/storage.py"]
    REP["src/report.py"]
    JSON[("config/*.json")]
    DB[("SQLite file")]
    OUT["stdout / report.html"]

    CLI -->|load_services| CFG
    CLI -->|run_probe| PRB
    CLI -->|record_checks, summaries| STO
    CLI -->|format, generate| REP
    PRB -->|ServiceConfig| CFG
    CFG --> JSON
    STO --> DB
    REP --> OUT
```

| Module | Role |
| --- | --- |
| `src/__init__.py` | Package marker. |
| `src/cli.py` | argparse entry point. Wires the other modules together and turns errors into exit codes (2 for config errors, 1 for SQLite or file errors). |
| `src/config.py` | Loads the JSON file and validates every field. Returns frozen `ServiceConfig` objects or raises `ConfigError`. |
| `src/probe.py` | Runs HTTP and TCP checks and returns a `CheckResult`. It never raises. Failures become results with `is_up = False` and a short error message. |
| `src/storage.py` | Creates the schema, inserts results in one transaction per round, and computes per-service summaries and recent failures in SQL. |
| `src/report.py` | Formats summaries as an aligned text table or a single-file HTML page. All values are HTML-escaped. |

`storage` and `report` only read plain attributes and dicts. They do not import `probe`, so each can be tested on its own.

## 3. Setup & Usage

Requires Python 3.11 or newer. Runtime has no third-party dependencies.

```powershell
git clone https://github.com/Shadow1z/service-status-logger.git
cd service-status-logger

# tests only
python -m pip install -r requirements-dev.txt
```

Run from the repository root:

```powershell
# one round of checks
python -m src.cli --config config/services.example.json check

# repeat every 30 seconds until Ctrl+C
python -m src.cli --config config/services.example.json watch --interval 30

# text summary, all history or the last 24 hours
python -m src.cli --config config/services.example.json summary
python -m src.cli --config config/services.example.json summary --window 24

# HTML report
python -m src.cli --config config/services.example.json report --window 24 --output report.html
```

Options `--config` and `--db` go before the subcommand. The database defaults to `status.db`.

For real use, copy the example to `config/services.json` (the default path, ignored by git) and edit it. Each service takes `name`, `type` (`http` or `tcp`), `target`, `timeout_seconds`, and `port` (required for `tcp`, optional override for `http`). HTTP services also accept `expected_status`.

## 4. Testing & Design Trade-offs

```powershell
python -m pytest
```

Tests live in `tests/` with one file per module, and CI runs them on every push and pull request.

**Failure mapping.** Every failed check is stored as a row with `is_up = 0`, so the tool keeps running when a service is down.

| Condition | Recorded as |
| --- | --- |
| Response status differs from expected | down, with status and `unexpected status N (expected M)` |
| DNS lookup fails | down, `DNS resolution failed: ...` |
| Timeout | down, `timed out` |
| Connection refused | down, `connection refused` |
| TLS error | down, `TLS error: ...` |
| Other network or protocol error | down, with a short description |

Redirects are not followed, so a 301 is a failure unless it is the expected status. Latency is stored when the server answered, and left empty when it did not.

**SQLite and local config.** One file, no server, and summaries are plain SQL. The cost is a single writer, which is fine for one machine running one `watch` process. Config is a local JSON file, so there is nothing to host and the example file doubles as documentation.

**Standard library only.** `urllib`, `socket`, `sqlite3` and `argparse` cover the needs. Nothing to pin or audit at runtime. The cost is a clumsier HTTP API than `requests`, and no connection reuse.

**Privacy split.** `config/services.json`, `*.db` and `*.html` are git-ignored. Only `config/services.example.json` is committed, with placeholder hosts. Targets may be internal hostnames or contain credentials, so the database stores the service name rather than the full target or URL, though DNS lookup errors can still include the failing hostname.

Known limits in v1.0:

- Socket timeouts apply per network step and do not bound DNS lookups.
- `watch` sleeps after each completed round and re-reads the config file on every cycle.
- Recent failures show the last 10 failures globally (not filtered by `--window`).
- On Windows, a closed local port can take ~2 seconds and report `timed out` instead of `connection refused`.

## 5. Next Improvements

- **Alerting:** notify on a state change (up to down, and back) rather than on every failed check.
- **Retention cleanup:** a command to delete rows older than N days, plus `VACUUM`. The table grows without bound today.
- **Docker packaging:** a small image that runs `watch`, with the config mounted read-only and the database on a volume.
