"""Tests for the HelloConexa console client."""

from __future__ import annotations

from decimal import Decimal
from io import StringIO
from types import SimpleNamespace

import pytest
from rich.console import Console

from smgw_theben_conexa.client import (
    _parse_channel_readings,
    _parse_gateway_info,
    _parse_usage_point_info,
    _parse_usage_points,
)
from smgw_theben_conexa.exceptions import ConexaNetworkError
from smgw_theben_conexa.formatting import format_decimal
from smgw_theben_conexa.hello import (
    HelloOptions,
    _display_value,
    _format_capture_time,
    collect_snapshot,
    main,
    render_snapshot,
)
from smgw_theben_conexa.models import DatabaseType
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
        logs: list[object] | None = None,
    ) -> None:
        self.info = _parse_gateway_info(
            smgw_info_payload(smgw_id="ETHE-TEST-0001", firmware={"version": "v-test"})
        )
        self.username = "TESTUSER"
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
                databases=[
                    {"database": database, "channels": channels}
                    for database in ("origin", "derived")
                ],
            )
        )
        self.readings = _parse_channel_readings(readings_payload(readings))
        self.connect_error = connect_error
        self.logs = logs or []
        self.active_called = False
        self.info_databases: list[object] = []
        self.reading_calls: list[dict[str, object]] = []
        self.log_counts: list[int | None] = []
        self.self_test_calls = 0
        self.timings: list[RequestTiming] = []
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

    def get_user_info(self):
        return self.points

    def get_preferred_usage_points(self):
        return self.points

    def get_active_usage_points(self):
        self.active_called = True
        return self.points

    def get_usage_point_info(self, usage_point_id: str, database: object = None):
        self.info_databases.append(database)
        return self.details

    def get_readings(self, *args: object, **kwargs: object):
        self.reading_calls.append(kwargs)
        return self.readings

    def get_log(self, count: int | None = None):
        self.log_counts.append(count)
        return self.logs

    def trigger_self_test(self) -> bool:
        self.self_test_calls += 1
        return True


def _console() -> tuple[Console, StringIO]:
    stream = StringIO()
    return (
        Console(file=stream, width=180, color_system=None, force_terminal=False),
        stream,
    )


def test_format_decimal_uses_german_separators_and_keeps_precision() -> None:
    assert format_decimal(Decimal("1234.5678")) == "1.234,5678"
    assert format_decimal(Decimal("-1234567.8")) == "-1.234.567,8"
    assert format_decimal(Decimal("0.000")) == "0"
    assert format_decimal(Decimal("-0.00")) == "0"
    assert format_decimal(Decimal("1000")) == "1.000"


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
    assert snapshot.measurements[0].name == "Active energy import"
    assert snapshot.measurements[1].name == "Active energy export"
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
        "Active energy import",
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


def test_collect_snapshot_applies_taf_database_raw_and_obis_filters() -> None:
    client = StubClient(
        channels=[
            {"obis": "0100010800ff", "scaler": "-1", "unit": "30"},
            {"obis": "0100020800ff", "scaler": "-1", "unit": "30"},
        ],
        readings=[
            {"obis": "0100010800ff", "readings": [reading(value="12345678")]},
            {"obis": "0100020800ff", "readings": [reading(value="100")]},
        ],
    )

    snapshot = collect_snapshot(
        [client],
        options=HelloOptions(
            database=DatabaseType.DERIVED,
            tariffs=frozenset({"7"}),
            raw=True,
            obis_filters=("1.8.0",),
        ),
    )

    assert client.active_called is True
    assert client.info_databases == [DatabaseType.DERIVED]
    assert client.reading_calls[0]["last_reading"] is True
    assert [(row.short_obis, row.value, row.unit) for row in snapshot.measurements] == [
        ("1.8.0", "12345678", "Wh")
    ]
    assert snapshot.database == "derived"
    assert snapshot.reading_scope == "letzter Wert"


def test_collect_snapshot_applies_taf_filter_to_active_points() -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
    )

    snapshot = collect_snapshot(
        [client],
        options=HelloOptions(tariffs=frozenset({"1"})),
    )

    assert client.active_called is True
    assert snapshot.measurements == []
    assert snapshot.errors == []


def test_collect_snapshot_skips_nonmatching_obis_filter_without_error() -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
    )

    snapshot = collect_snapshot(
        [client],
        options=HelloOptions(obis_filters=("2.8.0",)),
    )

    assert snapshot.measurements == []
    assert snapshot.errors == []


def test_collect_snapshot_reads_history_and_logbook() -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
        logs=[SimpleNamespace(time="2026-01-15T10:00:00Z", level="1", message="Testmeldung")],
    )

    snapshot = collect_snapshot(
        [client],
        options=HelloOptions(
            history=True,
            from_time="2026-01-01T00:00:00Z",
            to_time="2026-01-02T00:00:00Z",
            log_count=2,
        ),
    )

    assert client.log_counts == [2]
    assert client.reading_calls[0]["last_reading"] is False
    assert client.reading_calls[0]["fromtime"] is not None
    assert client.reading_calls[0]["totime"] is not None
    assert [(entry.account, entry.level, entry.message) for entry in snapshot.log_entries] == [
        (1, "1", "Testmeldung")
    ]
    assert snapshot.reading_scope == "2026-01-01T00:00:00Z bis 2026-01-02T00:00:00Z"


def test_collect_snapshot_history_defaults_to_last_24_hours() -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
    )

    snapshot = collect_snapshot([client], options=HelloOptions(history=True))

    assert client.reading_calls[0]["last_reading"] is False
    assert "fromtime" not in client.reading_calls[0]
    assert snapshot.reading_scope == "letzte 24 Stunden"


def test_render_snapshot_shows_logbook_self_test_and_hides_timings() -> None:
    console, stream = _console()
    snapshot = collect_snapshot(
        [
            StubClient(
                channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
                readings=[{"obis": "0100010800ff", "readings": [reading(value="1000")]}],
                logs=[
                    SimpleNamespace(
                        time="2026-01-15T10:00:00Z",
                        level="2",
                        message="Warnmeldung",
                    )
                ],
            )
        ],
        options=HelloOptions(log_count=1),
    )
    snapshot.self_test_triggered = True
    snapshot.timings = [RequestTiming("readings", 0.5, 0.4, 0.1, 1, 200)]

    render_snapshot(snapshot, console, show_timings=False)
    output = stream.getvalue()

    assert "Logbuch" in output
    assert "Warnmeldung" in output
    assert "Gateway-Selbsttest wurde ausgelöst" in output
    assert "Zeitprofil" not in output


def test_main_forwards_cli_options(monkeypatch) -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="12345678")]}],
        logs=[SimpleNamespace(time="2026-01-15T10:00:00Z", level="1", message="Hallo")],
    )
    monkeypatch.setattr("smgw_theben_conexa.hello.create_clients_from_env", lambda: [client])
    console, stream = _console()

    assert (
        main(
            [
                "--database",
                "derived",
                "--taf",
                "7",
                "--history",
                "--obis",
                "1.8.0",
                "--raw",
                "--log",
                "2",
                "--self-test",
                "--no-timings",
            ],
            console=console,
        )
        == 0
    )
    assert client.active_called is True
    assert client.info_databases == [DatabaseType.DERIVED]
    assert client.reading_calls[0]["last_reading"] is False
    assert client.log_counts == [2]
    assert client.self_test_calls == 1
    assert "12345678 Wh" in stream.getvalue()
    assert "Hallo" in stream.getvalue()


def test_main_requires_both_time_bounds(monkeypatch) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--from", "2026-01-01T00:00:00Z"], console=_console()[0])

    assert exc_info.value.code == 2


def test_main_discover_renders_visible_usage_points(monkeypatch) -> None:
    client = StubClient(
        channels=[{"obis": "0100010800ff", "scaler": "-1", "unit": "30"}],
        readings=[{"obis": "0100010800ff", "readings": [reading(value="12345678")]}],
    )
    monkeypatch.setattr("smgw_theben_conexa.hello.create_clients_from_env", lambda: [client])
    console, stream = _console()

    assert main(["--discover"], console=console) == 0
    output = stream.getvalue()

    assert "Conexa Discovery" in output
    assert "TESTMETER0001" in output
    assert output.count("TESTMETER0001") == 1
    assert "Electricity" in output
    assert "1-0:1.8.0" in output
    assert "Active energy import" in output
    assert "0100010800ff" not in output
    assert "Faktor" in output
    assert "Rohwert × Faktor = Wert in der angegebenen Einheit" in output
    assert "0,1" in output
    assert "Wh" in output
    assert "Zählerstandsgangmessung" in output
    assert output.count("Zählerstandsgangmessung") == 1
    assert output.count("running") == 1
    assert "1.234,5678 kWh" in output
    assert "| 30" not in output
    assert "origin" in output
    assert "derived" in output
    assert "TAF" in output
