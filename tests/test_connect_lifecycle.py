"""Tests for connect(), validation, certificate setup and lifecycle helpers."""

from __future__ import annotations

import logging

import pytest

from smgw_theben_conexa import (
    ConexaAuthenticationError,
    ConexaClient,
    ConexaProtocolError,
)
from tests.factories import smgw_info_payload


def test_connect_without_ping_or_validation_only_prepares(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    monkeypatch.setattr(
        client, "check_connectivity", lambda: (_ for _ in ()).throw(AssertionError("pinged"))
    )

    assert client.connect(check_ping=False, validate=False) is True
    assert client.is_connected is True
    assert client._session_prepared is True
    assert client.user_id == ""
    assert client.gateway_info is None


def test_failed_ping_only_warns_and_connect_continues(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    monkeypatch.setattr(client, "check_connectivity", lambda: (False, "nope"))

    with caplog.at_level(logging.WARNING, logger="smgw_theben_conexa.client"):
        assert client.connect(check_ping=True, validate=False) is True

    assert "Reachability check failed: nope; trying anyway" in caplog.text
    assert client.is_connected


def test_connect_with_validation_fetches_gateway_info(
    prepared_client, fake_session, fake_response
) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    client.session = fake_session(fake_response(payload=smgw_info_payload()))

    assert client.connect(check_ping=False) is True

    assert client.is_connected is True
    assert client.gateway_info is not None
    assert client.gateway_info.firmware_info.version == "v3.87.0-cc"
    assert client.session.calls[0].json == {"method": "smgw-info"}


def test_connect_validation_401_resets_state(prepared_client, fake_session, fake_response) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    client.session = fake_session(fake_response(401, text="Unauthorized"))

    with pytest.raises(ConexaAuthenticationError):
        client.connect(check_ping=False)

    assert client.is_connected is False
    assert client._session_prepared is False
    assert client.user_id is None
    with pytest.raises(ConexaAuthenticationError, match="call connect"):
        client._post_json("smgw-info")


def test_connect_validation_protocol_error_resets_state(
    prepared_client, fake_session, fake_response
) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    client.session = fake_session(fake_response(payload=[]))

    with pytest.raises(ConexaProtocolError):
        client.connect(check_ping=False)

    assert client.is_connected is False
    assert client._session_prepared is False


def test_connect_https_downloads_certificate_and_sets_verify_path(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cert = tmp_path / "pin.pem"
    client = ConexaClient("gateway.example", cert_file=cert)
    calls: list[bool] = []
    monkeypatch.setattr(client, "download_certificate", lambda force=False: calls.append(force))

    assert client.connect(check_ping=False, validate=False) is True

    assert calls == [False]
    assert client.session.verify == str(cert)
    assert client.is_connected


def test_connect_https_without_verification_sets_session_verify_false(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = ConexaClient("gateway.example", cert_file=tmp_path / "pin.pem", verify_ssl=False)
    monkeypatch.setattr(client, "download_certificate", lambda force=False: None)

    client.connect(check_ping=False, validate=False)

    assert client.session.verify is False


def test_connect_http_does_not_touch_certificates(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    monkeypatch.setattr(
        client, "download_certificate", lambda force=False: (_ for _ in ()).throw(AssertionError())
    )

    assert client.connect(check_ping=False, validate=False)


def test_close_resets_state_and_closes_session(fake_session) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    session = fake_session()
    client.session = session
    client.connect(check_ping=False, validate=False)
    assert client.is_connected

    client.close()

    assert session.closed is True
    assert client.is_connected is False
    assert client._session_prepared is False
    assert client.user_id is None
    # closing twice must not fail
    client.close()


def test_context_manager_closes_even_on_exception(fake_session) -> None:
    client = ConexaClient("gateway.example", scheme="http")
    session = fake_session()
    client.session = session
    client.connect(check_ping=False, validate=False)

    with pytest.raises(RuntimeError, match="boom"), client as entered:
        assert entered is client
        raise RuntimeError("boom")

    assert session.closed is True
    assert client.is_connected is False


def test_repr_reflects_connected_state() -> None:
    client = ConexaClient("gateway.example", scheme="http")
    assert "connected=False" in repr(client)
    client.connect(check_ping=False, validate=False)
    assert "connected=True" in repr(client)
