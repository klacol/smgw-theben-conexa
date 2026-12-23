"""Tests for read-only permission and channel discovery."""

from __future__ import annotations

from smgw_theben_conexa import discover_gateway
from smgw_theben_conexa.client import (
    _parse_channel_readings,
    _parse_usage_point_info,
    _parse_usage_points,
)
from smgw_theben_conexa.exceptions import ConexaNetworkError
from tests.factories import (
    reading,
    readings_payload,
    usage_point,
    usage_point_info_payload,
    user_info_payload,
)


class StubDiscoveryClient:
    def __init__(
        self,
        username: str | None,
        points: list[object],
        details: dict[str, object] | None = None,
        *,
        user_info_error: Exception | None = None,
        detail_errors: dict[str, Exception] | None = None,
        readings: list[object] | None = None,
    ) -> None:
        self.username = username
        self.points = points
        self.details = details or {}
        self.user_info_error = user_info_error
        self.detail_errors = detail_errors or {}
        self.readings = readings or []
        self.reading_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def get_user_info(self):
        if self.user_info_error is not None:
            raise self.user_info_error
        return self.points

    def get_usage_point_info(self, usage_point_id: str):
        if usage_point_id in self.detail_errors:
            raise self.detail_errors[usage_point_id]
        return self.details[usage_point_id]

    def get_readings(self, *args: object, **kwargs: object):
        self.reading_calls.append((args, kwargs))
        return self.readings


def _usage_points(*points: dict[str, object]):
    return _parse_usage_points(user_info_payload(list(points)))


def _details(usage_point_id: str, databases: list[dict[str, object]]):
    return _parse_usage_point_info(
        usage_point_info_payload(usage_point_id=usage_point_id, databases=databases)
    )


def test_discover_gateway_reports_permissions_meters_and_channels() -> None:
    import_point = usage_point(
        usage_point_id="IMPORT.taf7.sm",
        name="Import",
        taf_number="7",
        meter_id="METER-IMPORT",
    )
    import_point["meter"].append({"meter-id": "METER-SHARED"})
    export_point = usage_point(
        usage_point_id="EXPORT.taf1.sm",
        name="Export",
        taf_number="1",
        taf_state="ready",
        meter_id="METER-EXPORT",
    )
    import_channel = {"obis": "0100010800ff", "scaler": "-1", "unit": "30"}
    derived_channel = {"obis": "0100100700ff", "scaler": "0", "unit": "27"}
    export_channel = {"obis": "0100020800ff", "scaler": "-1", "unit": "30"}
    import_client = StubDiscoveryClient(
        "user-import",
        _usage_points(import_point),
        {
            "IMPORT.taf7.sm": _details(
                "IMPORT.taf7.sm",
                [
                    {"database": "origin", "channels": [import_channel]},
                    {"database": "derived", "channels": [derived_channel]},
                ],
            )
        },
    )
    export_client = StubDiscoveryClient(
        "user-export",
        _usage_points(export_point),
        {
            "EXPORT.taf1.sm": _details(
                "EXPORT.taf1.sm",
                [{"database": "origin", "channels": [export_channel]}],
            )
        },
    )

    discovery = discover_gateway([import_client, export_client])

    assert [account.account for account in discovery.accounts] == [1, 2]
    assert [account.username for account in discovery.accounts] == ["user-import", "user-export"]

    import_account, export_account = discovery.accounts
    assert import_account.errors == []
    assert export_account.errors == []
    assert len(import_account.usage_points) == 1
    assert len(export_account.usage_points) == 1

    visible_import = import_account.usage_points[0]
    assert visible_import.usage_point_id == "IMPORT.taf7.sm"
    assert visible_import.usage_point_name == "Import"
    assert visible_import.taf_number == "7"
    assert visible_import.taf_state == "running"
    assert visible_import.is_running is True
    assert [meter.meter_id for meter in visible_import.meters] == [
        "METER-IMPORT",
        "METER-SHARED",
    ]
    assert [
        (
            channel.database,
            channel.medium,
            channel.obis,
            channel.name,
            channel.unit,
            channel.factor,
        )
        for channel in visible_import.channels
    ] == [
        ("origin", "Electricity", "1-0:1.8.0", "Active energy import", "Wh", "0,1"),
        ("derived", "Electricity", "1-0:16.7.0", "Active power total", "W", "1"),
    ]
    assert visible_import.channels[0].source_obis == "0100010800ff"
    assert visible_import.channels[0].unit_code == "30"
    assert visible_import.channels[0].scaler == "-1"
    assert visible_import.channels[0].display_value is None
    assert visible_import.taf_description == "Zählerstandsgangmessung"

    visible_export = export_account.usage_points[0]
    assert visible_export.taf_number == "1"
    assert visible_export.taf_state == "ready"
    assert visible_export.is_running is False
    assert [meter.meter_id for meter in visible_export.meters] == ["METER-EXPORT"]
    assert [(channel.database, channel.obis) for channel in visible_export.channels] == [
        ("origin", "1-0:2.8.0")
    ]


def test_discover_gateway_collects_account_error_and_continues() -> None:
    failed = StubDiscoveryClient(
        "broken-user", [], user_info_error=ConexaNetworkError("login failed")
    )
    point = usage_point(usage_point_id="OK.taf7.sm", taf_number="7")
    working = StubDiscoveryClient(
        "working-user",
        _usage_points(point),
        {"OK.taf7.sm": _details("OK.taf7.sm", [])},
    )

    discovery = discover_gateway([failed, working])

    assert discovery.accounts[0].errors == ["user-info: login failed"]
    assert discovery.accounts[0].usage_points == []
    assert discovery.accounts[1].errors == []
    assert len(discovery.accounts[1].usage_points) == 1


def test_discover_gateway_collects_usage_point_error_and_continues() -> None:
    first = usage_point(usage_point_id="BROKEN.taf7.sm", taf_number="7", meter_id="METER-1")
    second = usage_point(usage_point_id="OK.taf1.sm", taf_number="1", meter_id="METER-2")
    details = _details(
        "OK.taf1.sm",
        [
            {
                "database": "origin",
                "channels": [{"obis": "0100020800ff", "scaler": "-1", "unit": "30"}],
            }
        ],
    )
    client = StubDiscoveryClient(
        "partial-user",
        _usage_points(first, second),
        {"OK.taf1.sm": details},
        detail_errors={"BROKEN.taf7.sm": ConexaNetworkError("details unavailable")},
    )

    discovery = discover_gateway([client])

    account = discovery.accounts[0]
    assert len(account.usage_points) == 2
    broken, working = account.usage_points
    assert broken.usage_point_id == "BROKEN.taf7.sm"
    assert broken.channels == ()
    assert broken.errors == ["usage-point-info: details unavailable"]
    assert working.errors == []
    assert [channel.obis for channel in working.channels] == ["1-0:2.8.0"]


def test_discover_gateway_without_clients_returns_empty_report() -> None:
    discovery = discover_gateway([])

    assert discovery.accounts == []


def test_discover_gateway_can_fetch_latest_origin_readings() -> None:
    point = usage_point(usage_point_id="IMPORT.taf7.sm", taf_number="7", meter_id="METER-IMPORT")
    details = _details(
        "IMPORT.taf7.sm",
        [
            {
                "database": "origin",
                "channels": [{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
            },
            {
                "database": "derived",
                "channels": [
                    {"obis": "0100010800ff.1lgz0067558611.sm", "scaler": "-1", "unit": "30"}
                ],
            },
        ],
    )
    latest = _parse_channel_readings(
        readings_payload(
            [
                {
                    "obis": "0100010800ff",
                    "readings": [reading(value="12345678")],
                }
            ]
        )
    )
    client = StubDiscoveryClient(
        "user-import",
        _usage_points(point),
        {"IMPORT.taf7.sm": details},
        readings=latest,
    )

    discovery = discover_gateway([client], read_latest=True)

    discovered_point = discovery.accounts[0].usage_points[0]
    origin, derived = discovered_point.channels
    assert origin.display_value == "1.234,5678 kWh"
    assert origin.raw_value == "12345678"
    assert origin.captured_at is not None
    assert derived.display_value is None
    assert len(client.reading_calls) == 1
    args, kwargs = client.reading_calls[0]
    assert args == ("IMPORT.taf7.sm", "origin")
    assert kwargs == {"channels": ["0100010800ff"], "last_reading": True}
