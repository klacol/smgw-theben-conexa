"""Tests for the HelloConexa console client."""

from __future__ import annotations

from decimal import Decimal
from io import StringIO

from rich.console import Console

from smgw_theben_conexa.client import (
    _parse_channel_readings,
    _parse_gateway_info,
    _parse_usage_point_info,
    _parse_usage_points,
)
from smgw_theben_conexa.exceptions import ConexaNetworkError
from smgw_theben_conexa.hello import (
    _display_value,
    _format_capture_time,
    _format_decimal,
    collect_snapshot,
    main,
    render_snapshot,
)
from smgw_theben_conexa.timings import RequestTiming
from tests.factories import (
    reading,
    readings_payload,
    smgw_info_payload,
    usage_point,
    usage_point_info_payload,
    user_info_payload,
)


class StubClient:
    def __init__(
        self,
        *,
        channels: list[dict[str, str]],
        readings: list[dict[str, object]],
        connect_error: Exception | None = None,
    ) -> None:
        self.info = _parse_gateway_info(
            smgw_info_payload(smgw_id="ETHE-TEST-0001", firmware={"version": "v-test"})
        )
        self.gateway_info = None
        self.points = _parse_usage_points(
            user_info_payload(
                [
                    usage_point(
                        usage_point_id="TEST.taf7.sm",
                        taf_number="7",
                        meter_id="TESTMETER0001",
                    )
                ]
            )
        )
        self.details = _parse_usage_point_info(
            usage_point_info_payload(
                usage_point_id="TEST.taf7.sm",
                databases=[{"database": "origin", "channels": channels}],
            )
        )
        self.readings = _parse_channel_readings(readings_payload(readings))
        self.connect_error = connect_error
        self.entered = False
        self.exited = False

    def __enter__(self) -> StubClient:
        self.entered = True
        return self

    def __exit__(self, *args: object) -> None:
        self.exited = True

    def connect(self, check_ping: bool = True, validate: bool = True) -> bool:
        if self.connect_error is not None:
            raise self.connect_error
        assert check_ping is False
        if validate:
            self.gateway_info = self.info
        return True

    def get_gateway_info(self):
        return self.info

    def get_preferred_usage_points(self):
        return self.points

    def get_usage_point_info(self, usage_point_id: str, database: object = None):
        return self.details

    def get_readings(self, *args: object, **kwargs: object):
        return self.readings


def _console() -> tuple[Console, StringIO]:
    stream = StringIO()
    return (
        Console(file=stream, width=180, color_system=None, force_terminal=False),
        stream,
    )


def test_format_decimal_uses_german_separators_and_keeps_precision() -> None:
    assert _format_decimal(Decimal("1234.5678")) == "1.234,5678"
    assert _format_decimal(Decimal("-1234567.8")) == "-1.234.567,8"
    assert _format_decimal(Decimal("0.000")) == "0"
    assert _format_decimal(Decimal("-0.00")) == "0"
    assert _format_decimal(Decimal("1000")) == "1.000"


def test_format_capture_time_and_fallback() -> None:
    formatted = _format_capture_time("2026-01-15T10:29:57Z")

    assert formatted.startswith("15.01.2026 ")
    assert ":" in formatted
    assert _format_capture_time("not-a-timestamp") == "not-a-timestamp"


def test_display_value_scales_wh_to_kwh_and_keeps_units() -> None:
    assert _display_value("12345678", "-1", "30") == ("1.234,5678", "kWh")
    assert _display_value("450", "0", "27") == ("450", "W")
    assert _display_value("30", "-1", "32") == ("0,003", "kvarh")
    assert _display_value("1", "0", "999") == ("1", "Code 999")
    assert _display_value("not-a-number", "0", "30") == ("not-a-number", "kWh")


def test_collect_snapshot_merges_accounts_and_enriches_obis_names() -> None:
    account1 = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="12345678")]}],
    )
    account2 = StubClient(
        channels=[{"obis": "0100020800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100020800ff", "readings": [reading(value="87654321")]}],
    )

    snapshot = collect_snapshot([account1, account2])

    assert snapshot.gateway_id == "ETHE-TEST-0001"
    assert snapshot.firmware == "v-test"
    assert snapshot.connected_accounts == 2
    assert snapshot.total_accounts == 2
    assert snapshot.errors == []
    assert len(snapshot.measurements) == 2
    assert [
        (row.short_obis, row.value, row.unit, row.accounts) for row in snapshot.measurements
    ] == [
        ("1.8.0", "1.234,5678", "kWh", [1]),
        ("2.8.0", "8.765,4321", "kWh", [2]),
    ]
    assert snapshot.measurements[0].name == "Wirkenergie Bezug gesamt"
    assert snapshot.measurements[1].name == "Wirkenergie Lieferung gesamt"
    assert snapshot.measurements[0].taf == "7"
    assert snapshot.measurements[0].meter == "TESTMETER0001"


def test_collect_snapshot_merges_identical_measurement_across_accounts() -> None:
    def client() -> StubClient:
        return StubClient(
            channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
            readings=[{"obis": "0100010800ff", "readings": [reading(value="12345678")]}],
        )

    snapshot = collect_snapshot([client(), client()])

    assert len(snapshot.measurements) == 1
    assert snapshot.measurements[0].accounts == [1, 2]


def test_collect_snapshot_records_errors_and_continues_with_other_account() -> None:
    failed = StubClient(channels=[], readings=[], connect_error=ConexaNetworkError("boom"))
    working = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
    )

    snapshot = collect_snapshot([failed, working])

    assert snapshot.connected_accounts == 1
    assert snapshot.total_accounts == 2
    assert snapshot.errors == ["Konto 1: boom"]
    assert len(snapshot.measurements) == 1
    assert snapshot.measurements[0].accounts == [2]


def test_render_snapshot_contains_banner_meta_table_and_values() -> None:
    console, stream = _console()
    snapshot = collect_snapshot(
        [
            StubClient(
                channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
                readings=[{"obis": "0100010800ff", "readings": [reading(value="12345678")]}],
            )
        ]
    )

    render_snapshot(snapshot, console)
    output = stream.getvalue()

    for expected in (
        "Hello Conexa",
        "ETHE-TEST-0001",
        "v-test",
        "TESTMETER0001",
        "1.8.0",
        "Wirkenergie Bezug gesamt",
        "1.234,5678 kWh",
        "TAF",
        "Konto",
    ):
        assert expected in output


def test_render_snapshot_shows_hint_and_errors() -> None:
    console, stream = _console()
    snapshot = collect_snapshot(
        [StubClient(channels=[], readings=[], connect_error=ConexaNetworkError("kaputt"))]
    )

    render_snapshot(snapshot, console)
    output = stream.getvalue()

    assert "Keine Messwerte" in output
    assert "Konto 1: kaputt" in output


def test_render_snapshot_prints_gateway_and_client_time_profile() -> None:
    console, stream = _console()
    snapshot = collect_snapshot(
        [
            StubClient(
                channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
                readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
            )
        ]
    )
    snapshot.timings = [
        RequestTiming("smgw-info", 0.5, 0.45, 0.05, 2, 200),
        RequestTiming("readings", 0.5, 0.4, 0.1, 1, 200),
    ]
    snapshot.duration_seconds = 1.1

    render_snapshot(snapshot, console)
    output = stream.getvalue()

    assert "Zeitprofil" in output
    assert "smgw-info" in output
    assert "readings" in output
    assert "Gateway/Netz" in output
    assert "0,850 s" in output  # 0.45 + 0.40 gateway seconds
    assert "77,3 %" in output  # 0.85 / 1.10
    assert "0,250 s" in output  # wall time minus gateway wait
    assert "22,7 %" in output


def test_main_uses_context_manager_and_returns_zero_on_success(monkeypatch) -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="12345678")]}],
    )
    monkeypatch.setattr("smgw_theben_conexa.hello.create_clients_from_env", lambda: [client])
    console, stream = _console()

    assert main([], console=console) == 0
    assert client.entered is True
    assert client.exited is True
    assert "Hello Conexa" in stream.getvalue()


def test_main_reports_configuration_error(monkeypatch) -> None:
    def fail():
        raise ValueError("CONEXA_IP_ADDRESS fehlt")

    monkeypatch.setattr("smgw_theben_conexa.hello.create_clients_from_env", fail)
    console, stream = _console()

    assert main([], console=console) == 2
    assert "CONEXA_IP_ADDRESS fehlt" in stream.getvalue()
