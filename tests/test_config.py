import json

import pytest

from src.config import ConfigError, load_services, parse_services


def http_entry(**overrides):
    entry = {
        "name": "web",
        "type": "http",
        "target": "http://localhost:8080/health",
        "timeout_seconds": 2,
    }
    entry.update(overrides)
    return entry


def tcp_entry(**overrides):
    entry = {
        "name": "db",
        "type": "tcp",
        "target": "127.0.0.1",
        "port": 5432,
        "timeout_seconds": 1.5,
    }
    entry.update(overrides)
    return entry


def test_valid_config_parses_both_types():
    services = parse_services([http_entry(), tcp_entry()])

    assert [s.name for s in services] == ["web", "db"]
    assert services[0].type == "http"
    assert services[0].expected_status == 200
    assert services[0].timeout_seconds == 2.0
    assert services[1].type == "tcp"
    assert services[1].port == 5432
    assert services[1].expected_status is None


def test_load_services_reads_file(tmp_path):
    path = tmp_path / "services.json"
    path.write_text(json.dumps([http_entry(), tcp_entry()]), encoding="utf-8")

    assert len(load_services(path)) == 2


def test_load_services_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_services(tmp_path / "absent.json")


def test_load_services_invalid_json(tmp_path):
    path = tmp_path / "services.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ConfigError, match="invalid JSON"):
        load_services(path)


@pytest.mark.parametrize("key", ["name", "type", "target", "timeout_seconds"])
def test_missing_required_key(key):
    entry = http_entry()
    del entry[key]

    with pytest.raises(ConfigError, match=f"{key}: missing required field"):
        parse_services([entry])


def test_tcp_missing_port():
    entry = tcp_entry()
    del entry["port"]

    with pytest.raises(ConfigError, match="port: missing required field"):
        parse_services([entry])


@pytest.mark.parametrize("timeout", [0, -1, -0.5])
def test_non_positive_timeout(timeout):
    with pytest.raises(ConfigError, match="timeout_seconds: must be greater than 0"):
        parse_services([http_entry(timeout_seconds=timeout)])


@pytest.mark.parametrize("timeout", ["5", None, True])
def test_non_numeric_timeout(timeout):
    with pytest.raises(ConfigError, match="timeout_seconds: must be a number"):
        parse_services([http_entry(timeout_seconds=timeout)])


@pytest.mark.parametrize("port", [0, -1, 65536, 99999])
def test_tcp_port_out_of_range(port):
    with pytest.raises(ConfigError, match="port: must be between 1 and 65535"):
        parse_services([tcp_entry(port=port)])


@pytest.mark.parametrize("port", ["5432", 80.5, True])
def test_tcp_port_wrong_type(port):
    with pytest.raises(ConfigError, match="port: must be an integer"):
        parse_services([tcp_entry(port=port)])


def test_http_port_override_out_of_range():
    with pytest.raises(ConfigError, match="port: must be between 1 and 65535"):
        parse_services([http_entry(port=70000)])


@pytest.mark.parametrize(
    "target",
    [
        "ftp://localhost/file",
        "localhost:8080",
        "http://",
        "not a url",
        "http://localhost:notaport/",
    ],
)
def test_malformed_http_url(target):
    with pytest.raises(ConfigError, match="target"):
        parse_services([http_entry(target=target)])


def test_duplicate_service_names():
    with pytest.raises(ConfigError, match="duplicate name 'web'"):
        parse_services([http_entry(), tcp_entry(name="web")])


def test_top_level_must_be_list():
    with pytest.raises(ConfigError, match="top level must be a list"):
        parse_services({"name": "web"})
