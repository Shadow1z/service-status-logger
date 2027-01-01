import socket
import ssl
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src.config import ServiceConfig
from src.probe import probe_http, probe_tcp, run_probe


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status = 200 if self.path == "/ok" else 503
        self.send_response(status)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


@pytest.fixture
def local_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


@pytest.fixture
def closed_port():
    """A loopback port that was free a moment ago and has no listener."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_service(url, **overrides):
    fields = dict(
        name="web", type="http", target=url, timeout_seconds=2.0, expected_status=200
    )
    fields.update(overrides)
    return ServiceConfig(**fields)


def tcp_service(host, port):
    return ServiceConfig(
        name="tcp", type="tcp", target=host, timeout_seconds=2.0, port=port
    )


def test_http_up_against_local_server(local_server):
    result = probe_http(http_service(f"http://127.0.0.1:{local_server}/ok"))

    assert result.is_up is True
    assert result.http_status == 200
    assert result.latency_ms is not None
    assert result.error is None


def test_http_unexpected_status_is_down(local_server):
    result = probe_http(http_service(f"http://127.0.0.1:{local_server}/fail"))

    assert result.is_up is False
    assert result.http_status == 503
    assert "unexpected status 503" in result.error


def test_http_expected_status_can_be_non_200(local_server):
    service = http_service(
        f"http://127.0.0.1:{local_server}/fail", expected_status=503
    )

    assert probe_http(service).is_up is True


def test_http_unreachable_loopback_port(closed_port):
    result = probe_http(http_service(f"http://127.0.0.1:{closed_port}/"))

    assert result.is_up is False
    assert result.http_status is None
    # Windows may report a timeout instead of an immediate refusal.\n    assert result.error in ("connection refused", "timed out")


def test_tcp_up_against_local_listener():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        result = probe_tcp(tcp_service("127.0.0.1", listener.getsockname()[1]))

    assert result.is_up is True
    assert result.latency_ms is not None
    assert result.error is None


def test_tcp_unreachable_loopback_port(closed_port):
    result = probe_tcp(tcp_service("127.0.0.1", closed_port))

    assert result.is_up is False
    # Windows may report a timeout instead of an immediate refusal.\n    assert result.error in ("connection refused", "timed out")


def test_tcp_invalid_hostname_is_down():
    # A name containing a NUL byte is rejected before any lookup happens.
    result = probe_tcp(tcp_service("bad\x00host", 80))

    assert result.is_up is False
    assert result.error


def test_http_dns_failure_is_down(monkeypatch):
    def fail_lookup(*args, **kwargs):
        raise socket.gaierror(-2, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", fail_lookup)

    result = probe_http(http_service("http://no-such-host.invalid/"))

    assert result.is_up is False
    assert result.error.startswith("DNS resolution failed")


def test_tcp_dns_failure_is_down(monkeypatch):
    def fail_lookup(*args, **kwargs):
        raise socket.gaierror(-2, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", fail_lookup)

    result = probe_tcp(tcp_service("no-such-host.invalid", 80))

    assert result.is_up is False
    assert result.error.startswith("DNS resolution failed")


def test_http_timeout_is_down(monkeypatch):
    def raise_timeout(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_timeout)

    result = probe_http(http_service("http://localhost/"))

    assert result.is_up is False
    assert result.error == "timed out"


def test_tcp_timeout_is_down(monkeypatch):
    def raise_timeout(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket, "create_connection", raise_timeout)

    result = probe_tcp(tcp_service("127.0.0.1", 80))

    assert result.is_up is False
    assert result.error == "timed out"


def test_http_ssl_error_is_down(monkeypatch):
    def raise_ssl(*args, **kwargs):
        raise ssl.SSLError(1, "certificate verify failed")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_ssl)

    result = probe_http(http_service("https://localhost/"))

    assert result.is_up is False
    assert result.http_status is None
    assert result.error.startswith("TLS error")


def test_http_ssl_error_wrapped_in_url_error_is_down(monkeypatch):
    def raise_wrapped(*args, **kwargs):
        raise urllib.error.URLError(ssl.SSLError(1, "handshake failure"))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_wrapped)

    result = probe_http(http_service("https://localhost/"))

    assert result.is_up is False
    assert result.error.startswith("TLS error")


def test_run_probe_dispatches_by_type(closed_port):
    result = run_probe(tcp_service("127.0.0.1", closed_port))

    assert result.check_type == "tcp"
    assert result.is_up is False

