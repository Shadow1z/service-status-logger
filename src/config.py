"""Load and validate service definitions from a JSON file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

VALID_TYPES = ("http", "tcp")
DEFAULT_EXPECTED_STATUS = 200


class ConfigError(Exception):
    """Raised when the configuration is missing, malformed or invalid."""


@dataclass(frozen=True)
class ServiceConfig:
    name: str
    type: str
    target: str
    timeout_seconds: float
    port: int | None = None
    expected_status: int | None = None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fail(index: int, field: str, message: str) -> ConfigError:
    return ConfigError(f"services[{index}].{field}: {message}")


def _require(entry: dict[str, Any], index: int, field: str) -> Any:
    if field not in entry:
        raise _fail(index, field, "missing required field")
    return entry[field]


def _parse_port(value: Any, index: int) -> int:
    if not _is_int(value):
        raise _fail(index, "port", "must be an integer")
    if not 1 <= value <= 65535:
        raise _fail(index, "port", "must be between 1 and 65535")
    return value


def _parse_http_target(target: str, index: int) -> None:
    parsed = urlparse(target)
    try:
        hostname = parsed.hostname
        parsed.port  # raises ValueError on a malformed port
    except ValueError:
        raise _fail(index, "target", "malformed URL") from None
    if parsed.scheme not in ("http", "https") or not hostname:
        raise _fail(index, "target", "must be a valid http or https URL")


def _parse_service(entry: Any, index: int) -> ServiceConfig:
    if not isinstance(entry, dict):
        raise ConfigError(f"services[{index}]: must be an object")

    name = _require(entry, index, "name")
    if not isinstance(name, str) or not name.strip():
        raise _fail(index, "name", "must be a non-empty string")

    service_type = _require(entry, index, "type")
    if service_type not in VALID_TYPES:
        raise _fail(index, "type", f"must be one of {', '.join(VALID_TYPES)}")

    target = _require(entry, index, "target")
    if not isinstance(target, str) or not target.strip():
        raise _fail(index, "target", "must be a non-empty string")
    target = target.strip()

    timeout = _require(entry, index, "timeout_seconds")
    if not _is_number(timeout):
        raise _fail(index, "timeout_seconds", "must be a number")
    if timeout <= 0:
        raise _fail(index, "timeout_seconds", "must be greater than 0")

    port: int | None = None
    expected_status: int | None = None

    if service_type == "http":
        _parse_http_target(target, index)
        if entry.get("port") is not None:
            port = _parse_port(entry["port"], index)
        expected_status = entry.get("expected_status", DEFAULT_EXPECTED_STATUS)
        if not _is_int(expected_status):
            raise _fail(index, "expected_status", "must be an integer")
        if not 100 <= expected_status <= 599:
            raise _fail(index, "expected_status", "must be between 100 and 599")
    else:
        if "/" in target or any(c.isspace() for c in target):
            raise _fail(index, "target", "must be a hostname or IP address")
        port = _parse_port(_require(entry, index, "port"), index)

    return ServiceConfig(
        name=name.strip(),
        type=service_type,
        target=target,
        timeout_seconds=float(timeout),
        port=port,
        expected_status=expected_status,
    )


def parse_services(data: Any) -> list[ServiceConfig]:
    """Validate raw decoded JSON (a list of service objects)."""
    if not isinstance(data, list):
        raise ConfigError("top level must be a list of services")

    services: list[ServiceConfig] = []
    seen: dict[str, int] = {}
    for index, entry in enumerate(data):
        service = _parse_service(entry, index)
        if service.name in seen:
            raise _fail(
                index,
                "name",
                f"duplicate name {service.name!r} (first used at index {seen[service.name]})",
            )
        seen[service.name] = index
        services.append(service)
    return services


def load_services(path: str | Path) -> list[ServiceConfig]:
    """Read a JSON file and return validated service definitions."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror or exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path}: {exc}") from exc
    return parse_services(data)
