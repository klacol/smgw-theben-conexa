"""Tests for create_client_from_env and .env loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from smgw_theben_conexa import (
    ConexaClient,
    create_client_from_env,
    create_clients_from_env,
)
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
    "CONEXA_SERVER_HOSTNAME",
    "CONEXA_USERNAME1",
    "CONEXA_PASSWORD1",
    "CONEXA_USERNAME2",
    "CONEXA_PASSWORD2",
    "CONEXA_USERNAME3",
    "CONEXA_PASSWORD3",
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


def test_server_hostname_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "192.0.2.10")
    monkeypatch.setenv("CONEXA_SERVER_HOSTNAME", "ethe0300186023.sm")

    client = create_client_from_env(load_env_file=False)

    assert client.server_hostname == "ethe0300186023.sm"


def test_numbered_credentials_create_one_client_per_pair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME1", "user-one")
    monkeypatch.setenv("CONEXA_PASSWORD1", "password-one")
    monkeypatch.setenv("CONEXA_USERNAME2", "user-two")
    monkeypatch.setenv("CONEXA_PASSWORD2", "password-two")

    clients = create_clients_from_env(load_env_file=False)

    assert len(clients) == 2
    assert [client.username for client in clients] == ["user-one", "user-two"]
    assert [client.password for client in clients] == ["password-one", "password-two"]
    assert all(client.ip_address == "gateway.example" for client in clients)
    assert clients[0] is not clients[1]
    for client in clients:
        client.close()


def test_numbered_credentials_are_ordered_by_index(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME10", "ten")
    monkeypatch.setenv("CONEXA_PASSWORD10", "ten-pw")
    monkeypatch.setenv("CONEXA_USERNAME2", "two")
    monkeypatch.setenv("CONEXA_PASSWORD2", "two-pw")

    clients = create_clients_from_env(load_env_file=False)

    assert [client.username for client in clients] == ["two", "ten"]
    for client in clients:
        client.close()


def test_single_client_factory_requires_index_with_multiple_numbered_pairs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME1", "user-one")
    monkeypatch.setenv("CONEXA_PASSWORD1", "password-one")
    monkeypatch.setenv("CONEXA_USERNAME2", "user-two")
    monkeypatch.setenv("CONEXA_PASSWORD2", "password-two")

    with pytest.raises(ValueError, match="create_clients_from_env"):
        create_client_from_env(load_env_file=False)

    client = create_client_from_env(load_env_file=False, credential_index=2)
    assert client.username == "user-two"
    assert client.password == "password-two"


def test_single_numbered_pair_works_with_create_client_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME1", "only-user")
    monkeypatch.setenv("CONEXA_PASSWORD1", "only-password")

    client = create_client_from_env(load_env_file=False)

    assert client.username == "only-user"
    assert client.password == "only-password"


@pytest.mark.parametrize("index", [0, 3, -1])
def test_unknown_or_invalid_credential_index_is_rejected(
    monkeypatch: pytest.MonkeyPatch, index: int
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")

    with pytest.raises(ValueError, match="credential_index|numbered CONEXA"):
        create_client_from_env(load_env_file=False, credential_index=index)


def test_classic_credentials_and_numbered_credentials_can_coexist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")
    monkeypatch.setenv("CONEXA_USERNAME", "classic-user")
    monkeypatch.setenv("CONEXA_PASSWORD", "classic-password")
    monkeypatch.setenv("CONEXA_USERNAME1", "numbered-user")
    monkeypatch.setenv("CONEXA_PASSWORD1", "numbered-password")

    clients = create_clients_from_env(load_env_file=False)

    assert [client.username for client in clients] == ["classic-user", "numbered-user"]
    # The classic pair retains the behaviour of the original single-client factory.
    assert create_client_from_env(load_env_file=False).username == "classic-user"


def test_no_configured_credentials_creates_unauthenticated_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "gateway.example")

    clients = create_clients_from_env(load_env_file=False)

    assert len(clients) == 1
    assert clients[0].username is None
    assert clients[0].session.auth is None
