"""Tests for log requests, parameter validation and parsing."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from smgw_theben_conexa import ConexaProtocolError
from tests.factories import log_entry, log_payload

TIME = "2026-01-15T10:00:00Z"


def _wire(client, fake_session, fake_response):
    client.session = fake_session(fake_response(payload=log_payload()))


def test_get_log_parses_entry(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    entries = prepared_client.get_log(count=1)

    assert len(entries) == 1
    entry = entries[0]
    assert entry.index == "100"
    assert entry.record_number == "R-100"
    assert entry.event_id == "16001"
    assert entry.event_sub_id == "0"
    assert entry.level == "1"
    assert entry.outcome == "0"
    assert entry.vendor_id == "BSI"
    assert entry.subject_identity == "TEST.taf1.sm"
    assert entry.user_identity == "TEST.consumer.sm"
    assert entry.time == "2026-01-15T10:00:00Z"
    assert entry.message == "Beispiel-Logeintrag"
    assert entry.version == "1"
    assert prepared_client.session.calls[0].json == {"method": "log", "count": 1}


@pytest.mark.parametrize(
    ("kwargs", "expected_keys"),
    [
        ({}, set()),
        ({"fromtime": TIME}, {"fromtime"}),
        ({"totime": TIME}, {"totime"}),
        ({"fromtime": TIME, "totime": TIME}, {"fromtime", "totime"}),
        ({"fromindex": 5}, {"fromindex"}),
        ({"count": 5}, {"count"}),
        ({"fromindex": 5, "count": 10}, {"fromindex", "count"}),
        ({"fromtime": TIME, "count": 10}, {"fromtime", "count"}),
        ({"fromtime": TIME, "totime": TIME, "count": 10}, {"fromtime", "totime", "count"}),
    ],
)
def test_all_spec_permitted_parameter_combinations(
    prepared_client, fake_session, fake_response, kwargs, expected_keys
) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_log(**kwargs)

    sent = prepared_client.session.calls[0].json
    assert set(sent) == {"method", *expected_keys}
    assert sent["method"] == "log"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"fromindex": 1, "totime": TIME},
        {"fromindex": 1, "fromtime": TIME},
        {"fromindex": 1, "totime": TIME, "count": 1},
        {"totime": TIME, "count": 1},
        {"fromtime": TIME, "fromindex": 1, "count": 1},
        {"fromtime": TIME, "totime": TIME, "fromindex": 1},
        {"fromtime": TIME, "totime": TIME, "fromindex": 1, "count": 1},
    ],
)
def test_invalid_log_combinations_are_rejected_before_request(
    prepared_client, fake_session, kwargs
) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="Invalid combination"):
        prepared_client.get_log(**kwargs)

    assert prepared_client.session.calls == []


@pytest.mark.parametrize("count", [0, -1, True, "5", 1.5])
def test_invalid_count_is_rejected(prepared_client, fake_session, count) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="count"):
        prepared_client.get_log(count=count)

    assert prepared_client.session.calls == []


@pytest.mark.parametrize("fromindex", [-1, True, "1", 1.5])
def test_invalid_fromindex_is_rejected(prepared_client, fake_session, fromindex) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="fromindex"):
        prepared_client.get_log(fromindex=fromindex)

    assert prepared_client.session.calls == []


@pytest.mark.parametrize(("count", "expected"), [(1, 1), (1500, 1500), (1501, 1500), (10**6, 1500)])
def test_count_is_capped_at_protocol_maximum(
    prepared_client, fake_session, fake_response, count, expected
) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_log(count=count)

    assert prepared_client.session.calls[0].json["count"] == expected


def test_datetime_arguments_are_converted_to_utc(
    prepared_client, fake_session, fake_response
) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_log(
        fromtime=datetime(2026, 1, 15, 11, 0, tzinfo=UTC),
        totime=datetime(2026, 1, 15, 13, 0, tzinfo=UTC).astimezone(),
    )

    sent = prepared_client.session.calls[0].json
    assert sent["fromtime"] == "2026-01-15T11:00:00Z"
    # astimezone() without argument uses the local timezone; the instant stays the same.
    assert sent["totime"] == "2026-01-15T13:00:00Z"


def test_naive_datetime_is_treated_as_utc(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_log(fromtime=datetime(2026, 1, 15, 12, 30))

    assert prepared_client.session.calls[0].json["fromtime"] == "2026-01-15T12:30:00Z"


def test_offset_time_is_converted(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response)

    prepared_client.get_log(fromtime="2026-01-15T11:00:00+01:00")

    assert prepared_client.session.calls[0].json["fromtime"] == "2026-01-15T10:00:00Z"


def test_invalid_timestamp_is_rejected(prepared_client, fake_session) -> None:
    prepared_client.session = fake_session()

    with pytest.raises(ValueError, match="ISO-8601"):
        prepared_client.get_log(fromtime="not-a-date")

    assert prepared_client.session.calls == []


def test_non_string_non_datetime_timestamp_is_rejected(prepared_client) -> None:
    with pytest.raises(TypeError, match="ISO-8601"):
        prepared_client.get_log(fromtime=123)  # type: ignore[arg-type]


def test_empty_entries_list(prepared_client, fake_session, fake_response) -> None:
    prepared_client.session = fake_session(fake_response(payload=log_payload(entries=[])))

    assert prepared_client.get_log() == []


def test_multiple_entries_preserve_order(prepared_client, fake_session, fake_response) -> None:
    entries = [log_entry(index="2", message="first"), log_entry(index="1", message="second")]
    prepared_client.session = fake_session(fake_response(payload=log_payload(entries=entries)))

    result = prepared_client.get_log()

    assert [entry.index for entry in result] == ["2", "1"]
    assert [entry.message for entry in result] == ["first", "second"]


def test_missing_log_object_is_protocol_error(prepared_client, fake_session, fake_response) -> None:
    prepared_client.session = fake_session(fake_response(payload={"method": "log"}))

    with pytest.raises(ConexaProtocolError, match="log"):
        prepared_client.get_log()


def test_missing_entries_is_protocol_error(prepared_client, fake_session, fake_response) -> None:
    prepared_client.session = fake_session(fake_response(payload={"log": {}}))

    with pytest.raises(ConexaProtocolError, match="entries"):
        prepared_client.get_log()


@pytest.mark.parametrize("entries", [None, "x", {}, [1]])
def test_malformed_entries_are_protocol_errors(
    prepared_client, fake_session, fake_response, entries
) -> None:
    prepared_client.session = fake_session(fake_response(payload={"log": {"entries": entries}}))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_log()
