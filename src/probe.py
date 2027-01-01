"""Run HTTP and TCP health probes and return structured results."""
from __future__ import annotations

import http.client
import socket
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from .config import ServiceConfig

USER_AGENT = "service-status-logger/1.0"


@dataclass(frozen=True)
class CheckResult:
    service_name: str
    checked_at: str
    check_type: str
    is_up: bool
    http_status: int | None = None
    latency_ms: float | None = None
    error: str | None = None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Report redirect responses as-is instead of following them."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _elapsed_ms(start: float) -> float:
    return float(round((time.monotonic() - start) * 1000))


def _is_timeout(exc: BaseException) -> bool:
    return isinstance(exc, (TimeoutError, socket.timeout))


def _describe_os_error(exc: BaseException) -> str:
    """Map a low-level exception to a short, stable error message."""
    if isinstance(exc, socket.gaierror):
        return f"DNS resolution failed: {exc.strerror or exc}"
    if _is_timeout(exc):
        return "timed out"
    if isinstance(exc, ssl.SSLError):
        return f"TLS error: {getattr(exc, 'reason', None) or exc}"
    if isinstance(exc, ConnectionRefusedError):
        return "connection refused"
    if isinstance(exc, ConnectionError):
        return f"connection error: {exc}"
    if isinstance(exc, OSError):
        return f"network error: {exc.strerror or exc}"
    return f"{type(exc).__name__}: {exc}"


def _http_url(service: ServiceConfig) -> str:
    """Apply the optional port override to the configured URL."""
    if service.port is None:
        return service.target
    parsed = urlparse(service.target)
    host = parsed.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    userinfo = ""
    if parsed.username:
        userinfo = parsed.username
        if parsed.password:
            userinfo += f":{parsed.password}"
        userinfo += "@"
    return parsed._replace(netloc=f"{userinfo}{host}:{service.port}").geturl()


def _result(
    service: ServiceConfig,
    checked_at: str,
    is_up: bool,
    *,
    http_status: int | None = None,
    latency_ms: float | None = None,
    error: str | None = None,
) -> CheckResult:
    return CheckResult(
        service_name=service.name,
        checked_at=checked_at,
        check_type=service.type,
        is_up=is_up,
        http_status=http_status,
        latency_ms=latency_ms,
        error=error,
    )


def _judge_status(
    service: ServiceConfig, checked_at: str, status: int, latency: float
) -> CheckResult:
    expected = service.expected_status if service.expected_status is not None else 200
    if status == expected:
        return _result(service, checked_at, True, http_status=status, latency_ms=latency)
    return _result(
        service,
        checked_at,
        False,
        http_status=status,
        latency_ms=latency,
        error=f"unexpected status {status} (expected {expected})",
    )


def probe_http(service: ServiceConfig) -> CheckResult:
    """Issue a GET request and compare the status with the expected one."""
    checked_at = _utc_now()
    start = time.monotonic()
    try:
        request = urllib.request.Request(
            _http_url(service), headers={"User-Agent": USER_AGENT}, method="GET"
        )
        opener = urllib.request.build_opener(
            _NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context())
        )
        with opener.open(request, timeout=service.timeout_seconds) as response:
            status = response.status
            response.read(1)
        return _judge_status(service, checked_at, status, _elapsed_ms(start))
    except urllib.error.HTTPError as exc:
        # The server answered; record its status code.
        latency = _elapsed_ms(start)
        exc.close()
        return _judge_status(service, checked_at, exc.code, latency)
    except urllib.error.URLError as exc:
        reason = exc.reason if isinstance(exc.reason, BaseException) else None
        message = _describe_os_error(reason) if reason else f"request failed: {exc.reason}"
        return _result(service, checked_at, False, error=message)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        return _result(service, checked_at, False, error=_describe_os_error(exc))
    except Exception as exc:  # a probe must never raise
        return _result(service, checked_at, False, error=f"{type(exc).__name__}: {exc}")


def probe_tcp(service: ServiceConfig) -> CheckResult:
    """Open a TCP connection to target:port and close it."""
    checked_at = _utc_now()
    start = time.monotonic()
    try:
        if service.port is None:
            raise ValueError("port is required for tcp checks")
        with socket.create_connection(
            (service.target, service.port), timeout=service.timeout_seconds
        ):
            latency = _elapsed_ms(start)
        return _result(service, checked_at, True, latency_ms=latency)
    except (OSError, ValueError, OverflowError) as exc:
        return _result(service, checked_at, False, error=_describe_os_error(exc))
    except Exception as exc:  # a probe must never raise
        return _result(service, checked_at, False, error=f"{type(exc).__name__}: {exc}")


def run_probe(service: ServiceConfig) -> CheckResult:
    """Dispatch to the probe matching the service type."""
    if service.type == "http":
        return probe_http(service)
    if service.type == "tcp":
        return probe_tcp(service)
    return _result(
        service, _utc_now(), False, error=f"unsupported check type {service.type!r}"
    )
