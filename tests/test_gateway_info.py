"""Tests for get_gateway_info."""

from __future__ import annotations

import pytest

from smgw_theben_conexa import ConexaProtocolError
from tests.factories import smgw_info_payload


def test_get_gateway_info_parses_all_fields(prepared_client, fake_session, fake_response) -> None:
    payload = smgw_info_payload()
    prepared_client.session = fake_session(fake_response(payload=payload))

    info = prepared_client.get_gateway_info()

    assert info.smgw_id == "ETHE-TEST-0001"
    assert info.smgw_state == "a0000000"
    assert info.smgw_time == "2026-01-15T10:30:00Z"
    assert info.firmware_info.component == "Firmware"
    assert info.firmware_info.version == "v3.87.0-cc"
    assert info.firmware_info.hash == "a" * 64
    assert info.version == "1.2.0"
    assert info.elapsed_time == "42 milliseconds"
    assert info.certificates["han"]["tls"] == "2d2d2d"
    assert info.certificates["wan"][0]["cert-index"] == "0"
    assert prepared_client.gateway_info is info
    assert prepared_client.session.calls[0].json == {"method": "smgw-info"}


def test_missing_smgw_info_object_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    prepared_client.session = fake_session(fake_response(payload={"method": "smgw-info"}))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_gateway_info()


def test_wrong_smgw_info_type_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    prepared_client.session = fake_session(fake_response(payload={"smgw-info": []}))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_gateway_info()


def test_missing_firmware_object_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    payload = smgw_info_payload()
    del payload["smgw-info"]["firmware-info"]
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_gateway_info()


def test_wrong_firmware_type_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    payload = smgw_info_payload()
    payload["smgw-info"]["firmware-info"] = "Firmware"
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_gateway_info()


def test_wrong_certificates_type_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    payload = smgw_info_payload(certificates=[])
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_gateway_info()


def test_absent_certificates_default_to_empty_dict(
    prepared_client, fake_session, fake_response
) -> None:
    payload = smgw_info_payload()
    del payload["smgw-info"]["certificates"]
    prepared_client.session = fake_session(fake_response(payload=payload))

    assert prepared_client.get_gateway_info().certificates == {}


def test_null_certificates_default_to_empty_dict(
    prepared_client, fake_session, fake_response
) -> None:
    payload = smgw_info_payload()
    payload["smgw-info"]["certificates"] = None
    prepared_client.session = fake_session(fake_response(payload=payload))

    assert prepared_client.get_gateway_info().certificates == {}


def test_missing_optional_strings_become_empty_strings(
    prepared_client, fake_session, fake_response
) -> None:
    payload = smgw_info_payload(firmware={"component": "Firmware"})
    del payload["elapsed-time"]
    prepared_client.session = fake_session(fake_response(payload=payload))

    info = prepared_client.get_gateway_info()

    assert info.firmware_info.version == ""
    assert info.firmware_info.hash == ""
    assert info.elapsed_time == ""


def test_numeric_values_are_coerced_to_text(prepared_client, fake_session, fake_response) -> None:
    payload = smgw_info_payload(smgw_id=123)
    prepared_client.session = fake_session(fake_response(payload=payload))

    assert prepared_client.get_gateway_info().smgw_id == "123"
