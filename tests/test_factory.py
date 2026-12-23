"""Tests for the programmatic create_client/create_clients factories."""

from __future__ import annotations

from pathlib import Path

import pytest

from smgw_theben_conexa import ConexaClient, create_client, create_clients


def test_create_client_forwards_explicit_settings(tmp_path: Path) -> None:
    cert_file = tmp_path / "gateway.pem"

    client = create_client(
        "gateway.example",
        8443,
        "example-user",
        "example-password",
        cert_file,
        False,
        12.5,
        scheme="https",
        api_path="/smgw/m2m/TEST.sm/json",
        server_hostname="gateway.example",
    )

    assert isinstance(client, ConexaClient)
    assert client.ip_address == "gateway.example"
    assert client.port == 8443
    assert client.username == "example-user"
    assert client.password == "example-password"
    assert client.cert_file == cert_file
    assert client.verify_ssl is False
    assert client.timeout == 12.5
    assert client.api_path == "/smgw/m2m/TEST.sm/json"
    assert client.server_hostname == "gateway.example"


def test_create_client_ignores_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONEXA_IP_ADDRESS", "environment.example")
    monkeypatch.setenv("CONEXA_PORT", "not-a-port")

    client = create_client("explicit.example")

    assert client.ip_address == "explicit.example"
    assert client.port == 443
    assert client.username is None


def test_create_clients_builds_one_client_per_credential_pair() -> None:
    clients = create_clients(
        "gateway.example",
        [("import-user", "import-password"), ("export-user", "export-password")],
        port=8443,
        verify_ssl=False,
        timeout=5,
    )

    assert [client.username for client in clients] == ["import-user", "export-user"]
    assert [client.password for client in clients] == ["import-password", "export-password"]
    assert all(client.ip_address == "gateway.example" for client in clients)
    assert all(client.port == 8443 for client in clients)
    assert all(client.verify_ssl is False for client in clients)
    assert all(client.timeout == 5 for client in clients)


def test_create_clients_without_credentials_returns_unauthenticated_client() -> None:
    clients = create_clients("gateway.example")

    assert len(clients) == 1
    assert clients[0].username is None
    assert clients[0].password is None


def test_create_clients_rejects_incomplete_credential_pair() -> None:
    with pytest.raises(ValueError, match="provided together"):
        create_clients("gateway.example", [("example-user", None)])
