"""Tests for dataclasses, enums, exceptions and selection helpers."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

import conexa_client
import smgw_theben_conexa
from smgw_theben_conexa import (
    DatabaseType,
    FirmwareInfo,
    LogLevel,
    Meter,
    Reading,
    SmgwInfo,
    UsagePoint,
    UsagePointInfo,
    group_usage_points_by_meter,
    select_active_usage_points,
    select_preferred_usage_points,
)
from smgw_theben_conexa.exceptions import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaClientError,
    ConexaNetworkError,
    ConexaProtocolError,
)


def _point(taf_number: str, state: str, name: str, meters: list[str] | None = None) -> UsagePoint:
    return UsagePoint(
        usage_point_id=f"TEST.{name}.sm",
        usage_point_name=name,
        metering_point_id="DE-TEST",
        taf_number=taf_number,
        taf_state=state,
        start_time="2025-01-01T00:00:00Z",
        end_time="",
        capture_time="00:00:00",
        delivery_id="emt-test",
        on_demand_profile_configured="true",
        billing_periods=[],
        meter=[Meter(meter_id=meter_id) for meter_id in (meters or [])],
    )


def test_database_type_values() -> None:
    assert [item.value for item in DatabaseType] == [
        "origin",
        "derived",
        "calculated",
        "daily",
    ]


def test_database_type_is_a_string_enum() -> None:
    assert DatabaseType.ORIGIN == "origin"
    assert DatabaseType("daily") is DatabaseType.DAILY


def test_log_level_values() -> None:
    assert LogLevel.INFORMATIONAL.value == 1
    assert LogLevel.WARNING.value == 2
    assert LogLevel.ERROR.value == 3
    assert LogLevel.ALERT.value == 4


@pytest.mark.parametrize(
    ("state", "expected"),
    [("running", True), ("ready", False), ("archive", False), ("", False)],
)
def test_usage_point_is_running(state: str, expected: bool) -> None:
    assert _point("1", state, "p").is_running is expected


def test_select_active_usage_points_prefers_taf7_and_keeps_other_running() -> None:
    points = [
        _point("1", "running", "first"),
        _point("7", "ready", "not-running-taf7"),
        _point("2", "running", "second"),
        _point("7", "running", "preferred"),
        _point("1", "ready", "inactive"),
    ]

    selected = select_active_usage_points(points)

    assert [point.usage_point_name for point in selected] == ["preferred", "first", "second"]


def test_select_active_usage_points_empty() -> None:
    assert select_active_usage_points([]) == []
    assert select_active_usage_points([_point("1", "ready", "inactive")]) == []


def test_group_usage_points_by_meter_supports_multiple_meters_and_shared_points() -> None:
    first = _point("7", "running", "taf7-a", ["METER-A"])
    second = _point("1", "running", "taf1-a", ["METER-A"])
    shared = _point("1", "running", "shared", ["METER-A", "METER-B"])

    grouped = group_usage_points_by_meter([first, second, shared])

    assert list(grouped) == ["METER-A", "METER-B"]
    assert [point.usage_point_name for point in grouped["METER-A"]] == [
        "taf7-a",
        "taf1-a",
        "shared",
    ]
    assert [point.usage_point_name for point in grouped["METER-B"]] == ["shared"]


def test_group_usage_points_by_meter_empty_meter_list_is_not_assumed() -> None:
    grouped = group_usage_points_by_meter(
        [_point("1", "running", "without-meter"), _point("7", "running", "with-meter", ["M"])]
    )

    assert list(grouped) == ["M"]
    assert [point.usage_point_name for point in grouped["M"]] == ["with-meter"]


def test_select_preferred_usage_points_avoids_taf1_taf7_duplicate_per_meter() -> None:
    points = [
        _point("1", "running", "a-old-view", ["METER-A"]),
        _point("7", "running", "a-current", ["METER-A"]),
        _point("1", "running", "b-only", ["METER-B"]),
        _point("1", "ready", "b-inactive", ["METER-B"]),
        _point("7", "running", "c-current", ["METER-C"]),
        _point("2", "running", "c-also-running", ["METER-C"]),
    ]

    selected = select_preferred_usage_points(points)

    assert [point.usage_point_name for point in selected] == [
        "a-current",
        "b-only",
        "c-current",
    ]
    # All running views remain available through the non-deduplicating selector.
    assert len(select_active_usage_points(points)) == 5


def test_select_preferred_usage_points_keeps_ungrouped_running_with_global_taf7_preference() -> (
    None
):
    points = [
        _point("1", "running", "ungrouped-old"),
        _point("7", "running", "ungrouped-current"),
    ]

    assert [point.usage_point_name for point in select_preferred_usage_points(points)] == [
        "ungrouped-current"
    ]


def test_select_preferred_usage_points_empty_and_inactive() -> None:
    assert select_preferred_usage_points([]) == []
    assert select_preferred_usage_points([_point("7", "ready", "inactive", ["M"])]) == []


def test_usage_point_info_channels_are_typed_but_not_limited_to_known_obis() -> None:
    info = UsagePointInfo(
        usage_point_id="UP",
        usage_point_name="UP",
        taf_profile="",
        transparency_bit="true",
        emts=[],
        databases=[
            {
                "database": "origin",
                "channels": [
                    {"obis": "0100010800ff", "scaler": "-1", "unit": "30"},
                    {"obis": "0100020800ff", "scaler": "-1", "unit": "30"},
                    {"obis": "0100100700ff", "scaler": "0", "unit": "33"},
                    {"obis": "01000d0700ff", "scaler": "0", "unit": "33"},
                    {"obis": "0100630700ff", "scaler": "1", "unit": "33"},
                ],
            },
            {
                "database": "daily",
                "channels": [{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
            },
        ],
    )

    channels = info.channels("origin")

    assert [channel.obis for channel in channels] == [
        "0100010800ff",
        "0100020800ff",
        "0100100700ff",
        "01000d0700ff",
        "0100630700ff",
    ]
    assert channels[2].scaler == "0"
    assert channels[2].unit == "33"
    assert channels[2].database == "origin"
    assert info.channels(DatabaseType.DAILY)[0].database == "daily"


def test_usage_point_info_channels_can_return_all_databases() -> None:
    info = UsagePointInfo(
        usage_point_id="UP",
        usage_point_name="UP",
        taf_profile="",
        transparency_bit="true",
        emts=[],
        databases=[
            {"database": "origin", "channels": [{"obis": "A", "scaler": "0", "unit": "30"}]},
            {"database": "derived", "channels": [{"obis": "B", "scaler": "0", "unit": "30"}]},
        ],
    )

    assert [(channel.database, channel.obis) for channel in info.channels()] == [
        ("origin", "A"),
        ("derived", "B"),
    ]
    assert info.channels("calculated") == []


def test_usage_point_info_channels_ignores_malformed_channel_entries() -> None:
    info = UsagePointInfo(
        usage_point_id="UP",
        usage_point_name="UP",
        taf_profile="",
        transparency_bit="true",
        emts=[],
        databases=[
            {"database": "origin", "channels": ["bad", {"obis": "X", "scaler": "0", "unit": "30"}]},
            {"database": "derived", "channels": "not-a-list"},
        ],
    )

    assert [channel.obis for channel in info.channels()] == ["X"]


def test_exception_hierarchy() -> None:
    assert issubclass(ConexaAuthenticationError, ConexaAPIError)
    assert issubclass(ConexaAPIError, ConexaClientError)
    assert issubclass(ConexaNetworkError, ConexaClientError)
    assert issubclass(ConexaProtocolError, ConexaClientError)
    assert not issubclass(ConexaNetworkError, ConexaAPIError)


def test_api_error_attributes() -> None:
    error = ConexaAPIError("nope", status_code=403, response_body="reason")

    assert str(error) == "nope"
    assert error.status_code == 403
    assert error.response_body == "reason"


def test_api_error_optional_attributes() -> None:
    error = ConexaAPIError("nope")

    assert error.status_code is None
    assert error.response_body is None


def test_auth_error_accepts_status_and_body() -> None:
    error = ConexaAuthenticationError("denied", status_code=401, response_body="bad credentials")

    assert isinstance(error, ConexaAPIError)
    assert error.status_code == 401
    assert error.response_body == "bad credentials"


def test_smgw_info_extended_fields_are_optional() -> None:
    info = SmgwInfo(
        smgw_id="id",
        smgw_state="state",
        smgw_time="time",
        firmware_info=FirmwareInfo("Firmware", "v1", "hash"),
        certificates={},
    )

    assert info.version == ""
    assert info.elapsed_time == ""


def test_reading_signature_is_optional() -> None:
    reading = Reading("capture", "target", "1", "c", "m", "s", "owner")

    assert reading.signature is None


def test_all_public_names_resolve() -> None:
    for name in smgw_theben_conexa.__all__:
        assert hasattr(smgw_theben_conexa, name), name


def test_legacy_import_shim_exports_same_objects() -> None:
    assert conexa_client.ConexaClient is smgw_theben_conexa.ConexaClient
    assert conexa_client.ConexaNetworkError is ConexaNetworkError
    assert conexa_client.__version__ == smgw_theben_conexa.__version__


def test_version_matches_pyproject() -> None:
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert pyproject["project"]["version"] == smgw_theben_conexa.__version__
