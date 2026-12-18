"""Tests for the optional DNS/ICMP reachability check."""

from __future__ import annotations

import socket
import subprocess
from types import SimpleNamespace

import pytest

from smgw_theben_conexa import ConexaClient


def _client() -> ConexaClient:
    return ConexaClient("gateway.example", scheme="http")


@pytest.mark.parametrize(
    ("system", "expected_command"),
    [
        ("Windows", ["ping", "-n", "1", "-w", "3000", "192.0.2.10"]),
        ("Linux", ["ping", "-c", "1", "-W", "3", "192.0.2.10"]),
        ("Darwin", ["ping", "-c", "1", "-W", "3", "192.0.2.10"]),
    ],
)
def test_ping_command_and_success(
    monkeypatch: pytest.MonkeyPatch, system: str, expected_command: list[str]
) -> None:
    monkeypatch.setattr(socket, "gethostbyname", lambda host: "192.0.2.10")
    monkeypatch.setattr("smgw_theben_conexa.client.platform.system", lambda: system)
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("smgw_theben_conexa.client.subprocess.run", fake_run)

    ok, error = _client().check_connectivity()

    assert ok is True
    assert error == ""
    assert captured["command"] == expected_command
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["capture_output"] is True
    assert kwargs["timeout"] == 5
    assert kwargs["check"] is False


def test_dns_failure_returns_false_and_message(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(host: str) -> str:
        raise socket.gaierror("no such host")

    monkeypatch.setattr(socket, "gethostbyname", fail)

    ok, error = _client().check_connectivity()

    assert ok is False
    assert "DNS resolution failed" in error
    assert "no such host" in error


def test_ping_nonzero_return_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "gethostbyname", lambda host: "192.0.2.10")
    monkeypatch.setattr(
        "smgw_theben_conexa.client.subprocess.run",
        lambda *a, **kw: SimpleNamespace(returncode=1),
    )

    ok, error = _client().check_connectivity()

    assert ok is False
    assert "return code 1" in error


@pytest.mark.parametrize(
    "exception",
    [
        FileNotFoundError("ping missing"),
        subprocess.TimeoutExpired(["ping"], 5),
        PermissionError("not allowed"),
    ],
)
def test_ping_execution_errors_are_returned(
    monkeypatch: pytest.MonkeyPatch, exception: Exception
) -> None:
    monkeypatch.setattr(socket, "gethostbyname", lambda host: "192.0.2.10")

    def fail(*args, **kwargs):
        raise exception

    monkeypatch.setattr("smgw_theben_conexa.client.subprocess.run", fail)

    ok, error = _client().check_connectivity()

    assert ok is False
    assert "Ping failed" in error
    assert str(exception) in error


def test_custom_timeout_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "gethostbyname", lambda host: "192.0.2.10")
    monkeypatch.setattr("smgw_theben_conexa.client.platform.system", lambda: "Linux")
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["timeout"] = kwargs["timeout"]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("smgw_theben_conexa.client.subprocess.run", fake_run)

    ok, _ = _client().check_connectivity(timeout=7)

    assert ok is True
    assert captured["command"] == ["ping", "-c", "1", "-W", "7", "192.0.2.10"]
    assert captured["timeout"] == 9
