"""Tests for create_client_from_env and .env loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from smgw_theben_conexa import ConexaClient, create_client_from_env
from smgw_theben_conexa._version import __version__

ENV_NAMES = [
    "CONEXA_IP_ADDRESS",
    "CONEXA_PORT",
    "CONEXA_USERNAME",
    "CONEXA_PASSWORD",
    "CONEXA_SCHEME",
    "CONEXA_API_PATH",
    "CONEXA_CERT_FILE",
    "CONEXA_VERIFY_SSL",
    "CONEXA_TIMEOUT",
]


@pytest.fixture(autouse=True)
def clean_conexa_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_missing_host_raises() -> None:
    with pytest.raises(ValueError, match="CONEXA_IP_ADDRESS"):
        create_client_from_env(load_env_file=False)


def test_defaults_with_only_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")

    client = create_client_from_env(load_env_file=False)

    assert isinstance(client, ConexaClient)
    assert client.ip_address == "gateway.example"
    assert client.port == 443
    assert client.scheme == "https"
    assert client.api_path == "/smgw/m2m/"
    assert client.timeout == 30.0
    assert client.verify_ssl is True
    assert client.username is None


def test_all_supported_environment_variables(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_PORT", "8443")
    monkeypatch.setenv("CONEXA_USERNAME", "env-user")
    monkeypatch.setenv("CONEXA_PASSWORD", "env-password")
    monkeypatch.setenv("CONEXA_SCHEME", "https")
    monkeypatch.setenv("CONEXA_API_PATH", "/smgw/m2m/TEST.sm/json")
    monkeypatch.setenv("CONEXA_CERT_FILE", str(tmp_path / "env-pin.pem"))
    monkeypatch.setenv("CONEXA_VERIFY_SSL", "false")
    monkeypatch.setenv("CONEXA_TIMEOUT", "12.5")

    client = create_client_from_env(load_env_file=False)

    assert client.ip_address == "gateway.example"
    assert client.port == 8443
    assert client.scheme == "https"
    assert client.username == "env-user"
    assert client.password == "env-password"
    assert client.api_path == "/smgw/m2m/TEST.sm/json"
    assert client.cert_file == tmp_path / "env-pin.pem"
    assert client.verify_ssl is False
    assert client.timeout == 12.5
    assert "env-password" not in repr(client)


@pytest.mark.parametrize("port", ["abc", "443.5", "", "0", "70000"])
def test_invalid_port_environment(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_PORT", port)

    with pytest.raises(ValueError):
        create_client_from_env(load_env_file=False)


@pytest.mark.parametrize("timeout", ["fast", "", "0", "-5"])
def test_invalid_timeout_environment(monkeypatch: pytest.MonkeyPatch, timeout: str) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_TIMEOUT", timeout)

    with pytest.raises(ValueError):
        create_client_from_env(load_env_file=False)


@pytest.mark.parametrize("raw", ["1", "true", "TRUE", "yes", "on", " True "])
def test_true_boolean_values(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_VERIFY_SSL", raw)

    assert create_client_from_env(load_env_file=False).verify_ssl is True


@pytest.mark.parametrize("raw", ["0", "false", "FALSE", "no", "off", " False "])
def test_false_boolean_values(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_VERIFY_SSL", raw)

    assert create_client_from_env(load_env_file=False).verify_ssl is False


@pytest.mark.parametrize("raw", ["maybe", "", "2"])
def test_invalid_boolean_environment(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_VERIFY_SSL", raw)

    with pytest.raises(ValueError, match="boolean"):
        create_client_from_env(load_env_file=False)


def test_scheme_and_empty_cert_file_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_SCHEME", "http")
    monkeypatch.setenv("CONEXA_CERT_FILE", "")

    client = create_client_from_env(load_env_file=False)

    assert client.scheme == "http"
    assert client.cert_file is None


def test_username_without_password_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME", "only-user")

    with pytest.raises(ValueError, match="username and password"):
        create_client_from_env(load_env_file=False)


def test_dotenv_file_is_loaded_automatically(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "CONEXA_IP_ADDRESS=dotenv.example\n"
        "CONEXA_PORT=9443\n"
        "CONEXA_USERNAME=dotenv-user\n"
        "CONEXA_PASSWORD=dotenv-password\n",
        encoding="utf-8",
    )

    client = create_client_from_env()

    assert client.ip_address == "dotenv.example"
    assert client.port == 9443
    assert client.username == "dotenv-user"
    assert client.password == "dotenv-password"


def test_dotenv_can_be_disabled(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("CONEXA_IP_ADDRESS=dotenv.example\n", encoding="utf-8")

    with pytest.raises(ValueError, match="CONEXA_IP_ADDRESS"):
        create_client_from_env(load_env_file=False)


def test_existing_environment_wins_over_dotenv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "process.example")
    (tmp_path / ".env").write_text("CONEXA_IP_ADDRESS=dotenv.example\n", encoding="utf-8")

    assert create_client_from_env().ip_address == "process.example"


def test_version_constant_importable_from_legacy_shim() -> None:
    import conexa_client

    assert conexa_client.__version__ == __version__
