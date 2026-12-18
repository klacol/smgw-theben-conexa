"""Tests for reading requests, validation and parsing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from smgw_theben_conexa import ConexaProtocolError, DatabaseType
from tests.factories import reading, readings_payload

NOW = datetime(2026, 2, 1, 12, 0, tzinfo=UTC)


def _wire(client, fake_session, fake_response, payload=None):
    client.session = fake_session(
        fake_response(payload=readings_payload() if payload is None else payload)
    )


def _single_payload(client, fake_session, fake_response) -> dict:
    _wire(client, fake_session, fake_response)
    client.get_readings("TEST.taf1.sm", DatabaseType.ORIGIN, last_reading=True)
    return client.session.calls[0].json


def test_last_reading_parses_channel_and_reading(
    prepared_client, fake_session, fake_response
) -> None:
    payload = readings_payload(
        channels=[
            {
                "obis": "0100010800ff",
                "readings": [reading(value="1234567", signature="abcd")],
            },
            {
                "obis": "0100020800ff",
                "readings": [reading(value="-42")],
            },
        ]
    )
    _wire(prepared_client, fake_session, fake_response, payload)

    channels = prepared_client.get_readings("TEST.taf1.sm", DatabaseType.ORIGIN, last_reading=True)

    assert len(channels) == 2
    first_channel = channels[0]
    assert first_channel.obis == "0100010800ff"
    assert len(first_channel.readings) == 1
    reading_obj = first_channel.readings[0]
    assert reading_obj.value == "1234567"
    assert reading_obj.signature == "abcd"
    assert reading_obj.capture_time == "2026-01-15T10:29:57Z"
    assert reading_obj.target_time == "2026-01-15T10:30:00Z"
    assert reading_obj.cosem_status == "e002000000000000"
    assert reading_obj.meter_status == "00000000"
    assert reading_obj.smgw_status == "e0020000"
    assert reading_obj.owner_number == "taf1.sm"
    assert channels[1].readings[0].value == "-42"
    assert channels[1].readings[0].signature is None


def test_last_reading_payload_and_no_time_parameters(
    prepared_client, fake_session, fake_response
) -> None:
    payload = _single_payload(prepared_client, fake_session, fake_response)

    assert payload == {
        "method": "readings",
        "usage-point-id": "TEST.taf1.sm",
        "database": "origin",
        "last-reading": True,
    }


def test_last_reading_ignores_times(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings(
        "TEST.taf1.sm",
        DatabaseType.ORIGIN,
        last_reading=True,
        fromtime="not-a-date",
        totime="also-not-a-date",
    )

    sent = prepared_client.session.calls[0].json
    assert "fromtime" not in sent
    assert "totime" not in sent
    assert sent["last-reading"] is True


def test_default_reading_window_is_last_24_hours(
    prepared_client, fake_session, fake_response, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("smgw_theben_conexa.client._utcnow", lambda: NOW)
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings("TEST.taf1.sm", "origin")

    sent = prepared_client.session.calls[0].json
    assert sent["fromtime"] == "2026-01-31T12:00:00Z"
    assert sent["totime"] == "2026-02-01T12:00:00Z"
    assert sent["last-reading"] is False


def test_explicit_times_are_sent_as_utc_z(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings(
        "TEST.taf1.sm",
        "origin",
        fromtime="2026-01-01T01:00:00+01:00",
        totime="2026-01-01T02:00:00+01:00",
    )

    sent = prepared_client.session.calls[0].json
    assert sent["fromtime"] == "2026-01-01T00:00:00Z"
    assert sent["totime"] == "2026-01-01T01:00:00Z"


def test_naive_datetime_times_are_assumed_utc(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings(
        "TEST.taf1.sm",
        "origin",
        fromtime=datetime(2026, 1, 1, 0, 0),
        totime=datetime(2026, 1, 1, 1, 0),
    )

    sent = prepared_client.session.calls[0].json
    assert sent["fromtime"] == "2026-01-01T00:00:00Z"
    assert sent["totime"] == "2026-01-01T01:00:00Z"


@pytest.mark.parametrize(
    ("fromtime", "totime"),
    [
        ("2026-01-01T00:00:00Z", None),
        (None, "2026-01-01T01:00:00Z"),
    ],
)
def test_only_one_time_is_rejected_before_request(
    prepared_client, fake_session, fromtime, totime
) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="supplied together"):
        prepared_client.get_readings("TEST.taf1.sm", "origin", fromtime=fromtime, totime=totime)

    assert prepared_client.session.calls == []


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        ("2026-01-01T01:00:00Z", "2026-01-01T00:00:00Z"),
    ],
)
def test_empty_or_reversed_window_is_rejected(prepared_client, fake_session, start, end) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="earlier"):
        prepared_client.get_readings("TEST.taf1.sm", "origin", fromtime=start, totime=end)

    assert prepared_client.session.calls == []


def test_exactly_31_days_are_accepted(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=31)

    prepared_client.get_readings("TEST.taf1.sm", "origin", fromtime=start, totime=end)

    sent = prepared_client.session.calls[0].json
    assert sent["fromtime"] == "2026-01-01T00:00:00Z"
    assert sent["totime"] == "2026-02-01T00:00:00Z"


def test_more_than_31_days_are_rejected(prepared_client, fake_session) -> None:
    prepared_client.session = fake_session()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=31, seconds=1)

    with pytest.raises(ValueError, match="31 days"):
        prepared_client.get_readings("TEST.taf1.sm", "origin", fromtime=start, totime=end)

    assert prepared_client.session.calls == []


def test_invalid_timestamp_is_rejected(prepared_client) -> None:
    with pytest.raises(ValueError, match="ISO-8601"):
        prepared_client.get_readings(
            "TEST.taf1.sm", "origin", fromtime="bad", totime="2026-01-01T00:00:00Z"
        )


def test_channels_are_sent_as_obis_objects(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings(
        "TEST.taf1.sm",
        "origin",
        channels=[" 0100010800ff ", "0100020800ff"],
        last_reading=True,
    )

    sent = prepared_client.session.calls[0].json
    assert sent["channels"] == [{"obis": "0100010800ff"}, {"obis": "0100020800ff"}]
    assert "channel" not in sent["channels"][0]


def test_empty_channels_are_omitted(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings("TEST.taf1.sm", "origin", channels=[], last_reading=True)

    assert "channels" not in prepared_client.session.calls[0].json


def test_string_channels_are_rejected(prepared_client) -> None:
    with pytest.raises(TypeError, match="sequence"):
        prepared_client.get_readings(
            "TEST.taf1.sm", "origin", channels="0100010800ff", last_reading=True
        )


@pytest.mark.parametrize("channel", ["", "   ", 1, None])
def test_invalid_channel_values_are_rejected(prepared_client, channel) -> None:
    with pytest.raises(ValueError, match="OBIS"):
        prepared_client.get_readings(
            "TEST.taf1.sm", "origin", channels=[channel], last_reading=True
        )


@pytest.mark.parametrize("database", [DatabaseType.DERIVED, "daily", "calculated"])
def test_database_accepts_enum_and_string(
    prepared_client, fake_session, fake_response, database
) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_readings("TEST.taf1.sm", database, last_reading=True)

    expected = database.value if isinstance(database, DatabaseType) else database
    assert prepared_client.session.calls[0].json["database"] == expected


def test_unknown_database_is_rejected(prepared_client) -> None:
    with pytest.raises(ValueError, match="Unknown database"):
        prepared_client.get_readings("TEST.taf1.sm", "archive", last_reading=True)


@pytest.mark.parametrize("value", [1, 0, "true", None])
def test_last_reading_must_be_a_bool(prepared_client, value) -> None:
    with pytest.raises(TypeError, match="last_reading"):
        prepared_client.get_readings("TEST.taf1.sm", "origin", last_reading=value)


def test_empty_channel_readings_are_preserved(prepared_client, fake_session, fake_response) -> None:
    _wire(
        prepared_client,
        fake_session,
        fake_response,
        readings_payload(channels=[{"obis": "0100010800ff", "readings": []}]),
    )

    result = prepared_client.get_readings("TEST.taf1.sm", "origin", last_reading=True)

    assert len(result) == 1
    assert result[0].obis == "0100010800ff"
    assert result[0].readings == []


@pytest.mark.parametrize(
    "payload",
    [
        {"method": "readings"},
        {"readings": {}},
        {"readings": {"channels": None}},
        {"readings": {"channels": {}}},
        {"readings": {"channels": [1]}},
        {"readings": {"channels": [{"obis": "0100010800ff"}]}},
        {"readings": {"channels": [{"obis": "0100010800ff", "readings": {}}]}},
        {"readings": {"channels": [{"obis": "0100010800ff", "readings": [1]}]}},
    ],
)
def test_malformed_readings_responses_are_protocol_errors(
    prepared_client, fake_session, fake_response, payload
) -> None:
    prepared_client.session = fake_session(fake_response(payload=payload))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_readings("TEST.taf1.sm", "origin", last_reading=True)
