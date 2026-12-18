"""Tests for user-info parsing and active usage point selection."""

from __future__ import annotations

import pytest

from smgw_theben_conexa import ConexaProtocolError
from tests.factories import usage_point, user_info_payload


def _wire(client, fake_session, fake_response, payload):
    client.session = fake_session(fake_response(payload=payload))


def test_get_user_info_parses_points_periods_and_meters(
    prepared_client, fake_session, fake_response
) -> None:
    _wire(prepared_client, fake_session, fake_response, user_info_payload())

    points = prepared_client.get_user_info()

    assert len(points) == 2
    first, second = points
    assert first.usage_point_id == "TEST.taf1.sm"
    assert first.usage_point_name == "Haushalt TAF 1"
    assert first.metering_point_id == "DE0000000000000000000000000TEST"
    assert first.taf_number == "1"
    assert first.taf_state == "running"
    assert first.start_time == "2025-01-01T00:00:00Z"
    assert first.end_time == ""
    assert first.capture_time == "00:00:00"
    assert first.delivery_id == "emt-test"
    assert first.on_demand_profile_configured == "true"
    assert len(first.billing_periods) == 1
    assert first.billing_periods[0].start_time == "2026-01-01T00:00:00Z"
    assert first.billing_periods[0].end_time == "2026-01-01T00:15:00Z"
    assert first.meter[0].meter_id == "TESTMETER0001"
    assert second.taf_number == "7"
    assert second.is_running
    assert len(second.billing_periods) == 2
    assert second.meter[0].meter_id == "TESTMETER0002"
    assert prepared_client.session.calls[0].json == {"method": "user-info"}


def test_empty_usage_point_list(prepared_client, fake_session, fake_response) -> None:
    _wire(prepared_client, fake_session, fake_response, user_info_payload(points=[]))

    assert prepared_client.get_user_info() == []


def test_lowercase_billing_key_is_accepted(prepared_client, fake_session, fake_response) -> None:
    point = usage_point(
        use_legacy_billing_key=True,
        billing_period_count=2,
    )
    _wire(prepared_client, fake_session, fake_response, user_info_payload([point]))

    parsed = prepared_client.get_user_info()[0]

    assert len(parsed.billing_periods) == 2


def test_missing_usage_points_field_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    _wire(prepared_client, fake_session, fake_response, {"user-info": {}})

    with pytest.raises(ConexaProtocolError, match="usage-points"):
        prepared_client.get_user_info()


@pytest.mark.parametrize("points", [None, "x", {}, 3])
def test_usage_points_must_be_a_list(prepared_client, fake_session, fake_response, points) -> None:
    _wire(prepared_client, fake_session, fake_response, {"user-info": {"usage-points": points}})

    with pytest.raises(ConexaProtocolError, match="usage-points"):
        prepared_client.get_user_info()


def test_non_object_usage_point_is_protocol_error(
    prepared_client, fake_session, fake_response
) -> None:
    _wire(prepared_client, fake_session, fake_response, user_info_payload(points=["nope"]))

    with pytest.raises(ConexaProtocolError, match=r"usage-points\[0\]"):
        prepared_client.get_user_info()


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [("billing-Periods", "nope"), ("billing-periods", 1), ("meter", {})],
)
def test_collection_fields_must_be_lists(
    prepared_client, fake_session, fake_response, field, bad_value
) -> None:
    point = usage_point()
    if field == "billing-periods":
        del point["billing-Periods"]
    point[field] = bad_value
    _wire(prepared_client, fake_session, fake_response, user_info_payload([point]))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_user_info()


@pytest.mark.parametrize("field", ["billing-Periods", "meter"])
def test_collection_entries_must_be_objects(
    prepared_client, fake_session, fake_response, field
) -> None:
    point = usage_point()
    point[field] = ["nope"]
    _wire(prepared_client, fake_session, fake_response, user_info_payload([point]))

    with pytest.raises(ConexaProtocolError):
        prepared_client.get_user_info()


@pytest.mark.parametrize("field", ["billing-Periods", "meter"])
def test_null_optional_collections_become_empty(
    prepared_client, fake_session, fake_response, field
) -> None:
    point = usage_point()
    point[field] = None
    _wire(prepared_client, fake_session, fake_response, user_info_payload([point]))

    parsed = prepared_client.get_user_info()[0]

    if field == "billing-Periods":
        assert parsed.billing_periods == []
        assert parsed.meter
    else:
        assert parsed.billing_periods
        assert parsed.meter == []


def test_missing_fields_default_to_empty_strings(
    prepared_client, fake_session, fake_response
) -> None:
    point = {"usage-point-id": "ONLY-ID"}
    _wire(prepared_client, fake_session, fake_response, user_info_payload([point]))

    parsed = prepared_client.get_user_info()[0]

    assert parsed.usage_point_id == "ONLY-ID"
    assert parsed.taf_number == ""
    assert parsed.taf_state == ""
    assert parsed.billing_periods == []
    assert parsed.meter == []


def test_get_active_usage_points_prefers_taf7(prepared_client, fake_session, fake_response) -> None:
    points = [
        usage_point(usage_point_id="a", taf_number="1", taf_state="running"),
        usage_point(usage_point_id="b", taf_number="2", taf_state="ready"),
        usage_point(usage_point_id="c", taf_number="7", taf_state="running"),
        usage_point(usage_point_id="d", taf_number="2", taf_state="running"),
    ]
    _wire(prepared_client, fake_session, fake_response, user_info_payload(points))

    selected = prepared_client.get_active_usage_points()

    assert [point.usage_point_id for point in selected] == ["c", "a", "d"]
    assert [call.json["method"] for call in prepared_client.session.calls] == ["user-info"]


def test_get_meter_ids_returns_distinct_meters_across_usage_points(
    prepared_client, fake_session, fake_response
) -> None:
    points = [
        usage_point(usage_point_id="a", meter_id="METER-A"),
        usage_point(usage_point_id="b", meter_id="METER-B"),
        usage_point(usage_point_id="c", meter_id="METER-A"),
    ]
    _wire(prepared_client, fake_session, fake_response, user_info_payload(points))

    meter_ids = prepared_client.get_meter_ids()

    assert meter_ids == ["METER-A", "METER-B"]
    assert [call.json["method"] for call in prepared_client.session.calls] == ["user-info"]


def test_get_preferred_usage_points_deduplicates_taf1_taf7_per_meter(
    prepared_client, fake_session, fake_response
) -> None:
    points = [
        usage_point(
            usage_point_id="a-taf1",
            name="A TAF 1",
            taf_number="1",
            taf_state="running",
            meter_id="METER-A",
        ),
        usage_point(
            usage_point_id="a-taf7",
            name="A TAF 7",
            taf_number="7",
            taf_state="running",
            meter_id="METER-A",
        ),
        usage_point(
            usage_point_id="b-taf1",
            name="B TAF 1",
            taf_number="1",
            taf_state="running",
            meter_id="METER-B",
        ),
    ]
    _wire(prepared_client, fake_session, fake_response, user_info_payload(points))

    selected = prepared_client.get_preferred_usage_points()

    assert [point.usage_point_name for point in selected] == ["A TAF 7", "B TAF 1"]
    assert [call.json["method"] for call in prepared_client.session.calls] == ["user-info"]
