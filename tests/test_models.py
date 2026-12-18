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
    Reading,
    SmgwInfo,
    UsagePoint,
    select_active_usage_points,
)
from smgw_theben_conexa.exceptions import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaClientError,
    ConexaNetworkError,
    ConexaProtocolError,
)


def _point(taf_number: str, state: str, name: str) -> UsagePoint:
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
        meter=[],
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
