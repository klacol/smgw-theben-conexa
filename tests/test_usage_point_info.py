"""Tests for usage-point-info requests and parsing."""

from __future__ import annotations

import pytest

from smgw_theben_conexa import ConexaProtocolError, DatabaseType
from tests.factories import usage_point_info_payload


def test_get_usage_point_info_parses_details(prepared_client, fake_session, fake_response) -> None:
    payload = usage_point_info_payload()
    prepared_client.session = fake_session(fake_response(payload=payload))

    info = prepared_client.get_usage_point_info("TEST.taf1.sm")

    assert info.usage_point_id == "TEST.taf1.sm"
    assert info.usage_point_name == "Haushalt TAF 1"
    assert info.taf_profile == "3082116b06092a8648"
    assert info.transparency_bit == "true"
    assert info.emts == ["emt-test.sm"]
    assert info.databases[0]["database"] == "origin"
    assert info.databases[0]["channels"][0]["obis"] == "0100010800ff"
    assert prepared_client.session.calls[0].json == {
        "method": "usage-point-info",
        "usage-point-id": "TEST.taf1.sm",
    }


def test_database_filter_is_omitted_when_none(prepared_client, fake_session, fake_response) -> None:
    prepared_client.session = fake_session(fake_response(payload=usage_point_info_payload()))

    prepared_client.get_usage_point_info("TEST.taf1.sm", database=None)

    assert "database" not in prepared_client.session.calls[0].json


@pytest.mark.parametrize(
    ("database", "expected"),
    [
        (DatabaseType.ORIGIN, "origin"),
        (DatabaseType.DAILY, "daily"),
        ("derived", "derived"),
        ("calculated", "calculated"),
    ],
)
def test_database_filter_accepts_enum_and_string(
    prepared_client, fake_session, fake_response, database, expected
) -> None:
    prepared_client.session = fake_session(fake_response(payload=usage_point_info_payload()))

    prepared_client.get_usage_point_info("TEST.taf1.sm", database=database)

    assert prepared_client.session.calls[0].json["database"] == expected


def test_unknown_database_is_rejected_before_request(prepared_client, fake_session) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="Unknown database"):
        prepared_client.get_usage_point_info("TEST.taf1.sm", database="archive")

    assert prepared_client.session.calls == []


def test_missing_databases_field_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    payload = usage_point_info_payload()
    del payload["usage-point-info"]["databases"]
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError, match="databases"):
        prepared_client.get_usage_point_info("TEST.taf1.sm")


def test_missing_emts_field_is_protocol_error(prepared_client, fake_session, fake_response) -> None:
    payload = usage_point_info_payload()
    del payload["usage-point-info"]["emts"]
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError, match="emts"):
        prepared_client.get_usage_point_info("TEST.taf1.sm")


@pytest.mark.parametrize("bad_databases", [None, "x", {}, [1]])
def test_wrong_database_container_is_protocol_error(
    prepared_client, fake_session, fake_response, bad_databases
) -> None:
    payload = usage_point_info_payload()
    payload["usage-point-info"]["databases"] = bad_databases
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_usage_point_info("TEST.taf1.sm")


def test_wrong_emts_type_is_protocol_error(prepared_client, fake_session, fake_response) -> None:
    payload = usage_point_info_payload(emts="not-a-list")  # type: ignore[arg-type]
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError, match="emts"):
        prepared_client.get_usage_point_info("TEST.taf1.sm")
