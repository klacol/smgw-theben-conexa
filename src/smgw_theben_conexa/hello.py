"""HelloConexa: read live values and render a compact console snapshot."""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Sequence
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter
from typing import Any

from .client import ConexaClient, create_clients_from_env
from .exceptions import ConexaClientError
from .measurement import display_unit_name, scale_reading
from .models import DatabaseType
from .obis import parse_obis_code
from .obis_catalog import lookup_obis_code
from .timings import RequestTiming

try:
    from rich import box
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
except ModuleNotFoundError as exc:  # pragma: no cover - depends on optional extra
    raise SystemExit(
        "HelloConexa braucht das optionale Paket 'rich'. Installation: "
        "pip install 'smgw-theben-conexa[hello]'"
    ) from exc


@dataclass(slots=True)
class HelloMeasurement:
    """One displayed value from the gateway."""

    meter: str
    obis: str
    short_obis: str
    name: str
    value: str
    unit: str
    captured: str
    taf: str
    accounts: list[int] = field(default_factory=list)

    @property
    def value_with_unit(self) -> str:
        return f"{self.value} {self.unit}".strip()


@dataclass(slots=True)
class HelloSnapshot:
    """Everything HelloConexa knows after one read-only polling run."""

    queried_at: datetime
    gateway_id: str = "—"
    firmware: str = "—"
    connected_accounts: int = 0
    total_accounts: int = 0
    measurements: list[HelloMeasurement] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    timings: list[RequestTiming] = field(default_factory=list)
    duration_seconds: float = 0.0


def _format_decimal(value: Decimal) -> str:
    """Format a Decimal with German thousands separator and decimal comma."""

    raw = format(value, "f")
    sign = ""
    if raw.startswith("-"):
        sign, raw = "-", raw[1:]
    whole, separator, fraction = raw.partition(".")
    fraction = fraction.rstrip("0")
    if not fraction:
        separator = ""
    grouped = f"{int(whole):,}".replace(",", ".")
    result = f"{sign}{grouped}{',' + fraction if separator else ''}"
    return "0" if result == "-0" else result


def _format_capture_time(raw: str) -> str:
    """Show the gateway timestamp (UTC) in the local timezone when possible."""

    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone().strftime("%d.%m.%Y %H:%M:%S %z")


def _obis_details(raw: str) -> tuple[str, str]:
    try:
        short = parse_obis_code(raw).to_short_string()
    except (TypeError, ValueError):
        short = raw
    definition = lookup_obis_code(raw)
    return short, definition.name if definition is not None else "Unbekannter OBIS-Code"


def _display_value(raw_value: str, scaler: str, unit_code: str) -> tuple[str, str]:
    """Scale one raw value and return the German-formatted number and unit."""

    unit = display_unit_name(unit_code) or (f"Code {unit_code}" if unit_code else "")
    try:
        scaled = scale_reading(raw_value, scaler or "0", unit_code=unit_code)
    except (TypeError, ValueError):
        return raw_value, unit
    return _format_decimal(scaled), unit


def collect_snapshot(clients: Sequence[ConexaClient]) -> HelloSnapshot:
    """Connect sequentially and read the preferred latest value per active point."""

    started = perf_counter()
    initial_timing_counts = [len(getattr(client, "timings", [])) for client in clients]
    snapshot = HelloSnapshot(
        queried_at=datetime.now().astimezone(),
        total_accounts=len(clients),
    )
    rows: dict[tuple[str, str, str, str, str, str], HelloMeasurement] = {}

    for account, client in enumerate(clients, start=1):
        need_gateway_info = snapshot.gateway_id == "—"
        try:
            client.connect(check_ping=False, validate=need_gateway_info)
            info = client.gateway_info or client.get_gateway_info() if need_gateway_info else None
        except ConexaClientError as exc:
            snapshot.errors.append(f"Konto {account}: {exc}")
            continue

        snapshot.connected_accounts += 1
        if need_gateway_info and info is not None:
            snapshot.gateway_id = info.smgw_id
            snapshot.firmware = info.firmware_info.version

        try:
            points = client.get_preferred_usage_points()
        except ConexaClientError as exc:
            snapshot.errors.append(f"Konto {account}: {exc}")
            continue

        for point in points:
            try:
                details = client.get_usage_point_info(point.usage_point_id, DatabaseType.ORIGIN)
                channels = details.channels(DatabaseType.ORIGIN)
                by_obis: dict[str, list[Any]] = defaultdict(list)
                for channel in channels:
                    by_obis[channel.obis].append(channel)
                requested = list(
                    dict.fromkeys(channel.obis for channel in channels if channel.obis)
                )
                readings = client.get_readings(
                    point.usage_point_id,
                    DatabaseType.ORIGIN,
                    channels=requested or None,
                    last_reading=True,
                )
            except ConexaClientError as exc:
                snapshot.errors.append(f"Konto {account}: {exc}")
                continue

            meter = ", ".join(item.meter_id for item in point.meter) or "—"
            for channel_readings in readings:
                metadata = by_obis.get(channel_readings.obis, [None])[0]
                short_obis, name = _obis_details(channel_readings.obis)
                for reading in channel_readings.readings:
                    value, unit = _display_value(
                        reading.value,
                        metadata.scaler if metadata is not None else "0",
                        metadata.unit if metadata is not None else "",
                    )
                    captured = reading.capture_time or reading.target_time
                    key = (meter, channel_readings.obis, value, unit, captured, point.taf_number)
                    row = rows.get(key)
                    if row is None:
                        row = HelloMeasurement(
                            meter=meter,
                            obis=channel_readings.obis,
                            short_obis=short_obis,
                            name=name,
                            value=value,
                            unit=unit,
                            captured=captured,
                            taf=point.taf_number,
                        )
                        rows[key] = row
                    if account not in row.accounts:
                        row.accounts.append(account)

    snapshot.measurements = sorted(
        rows.values(), key=lambda row: (row.meter, row.short_obis, row.taf, row.accounts)
    )
    snapshot.timings = [
        timing
        for client, initial_count in zip(clients, initial_timing_counts, strict=True)
        for timing in getattr(client, "timings", [])[initial_count:]
    ]
    snapshot.duration_seconds = perf_counter() - started
    return snapshot


def _format_seconds(value: float) -> str:
    return f"{value:.3f}".replace(".", ",") + " s"


def _render_timing(snapshot: HelloSnapshot, console: Console) -> None:
    if not snapshot.timings:
        return

    by_method: dict[str, list[RequestTiming]] = {}
    for timing in snapshot.timings:
        by_method.setdefault(timing.method, []).append(timing)

    table = Table(
        title="Zeitprofil",
        title_style="bold magenta",
        box=box.SIMPLE_HEAVY,
        header_style="bold magenta",
        border_style="magenta",
        expand=True,
        padding=(0, 1),
    )
    table.add_column("Methode")
    table.add_column("Aufrufe", justify="right")
    table.add_column("HTTP", justify="right")
    table.add_column("Gateway", justify="right")
    table.add_column("Client", justify="right")
    table.add_column("Gesamt", justify="right")

    for method, entries in by_method.items():
        gateway = sum(entry.gateway_seconds for entry in entries)
        total = sum(entry.total_seconds for entry in entries)
        table.add_row(
            method,
            str(len(entries)),
            str(sum(entry.http_roundtrips for entry in entries)),
            _format_seconds(gateway),
            _format_seconds(sum(entry.client_seconds for entry in entries)),
            _format_seconds(total),
        )
    console.print(table)

    gateway_total = sum(entry.gateway_seconds for entry in snapshot.timings)
    wall_total = max(snapshot.duration_seconds, gateway_total)
    client_total = max(0.0, wall_total - gateway_total)
    gateway_percent = 0.0 if wall_total <= 0 else 100.0 * gateway_total / wall_total
    client_percent = 0.0 if wall_total <= 0 else 100.0 * client_total / wall_total
    summary = Text(justify="center")
    summary.append("Gateway/Netz  ", style="bold")
    summary.append(_format_seconds(gateway_total), style="bold green")
    summary.append(f" ({gateway_percent:.1f} %)".replace(".", ","))
    summary.append("   ·   ")
    summary.append("Client  ", style="bold")
    summary.append(_format_seconds(client_total), style="bold cyan")
    summary.append(f" ({client_percent:.1f} %)".replace(".", ","))
    summary.append(f"   ·   Gesamt {_format_seconds(wall_total)}", style="dim")
    console.print(summary)
    console.print()


def render_snapshot(snapshot: HelloSnapshot, console: Console) -> None:
    """Print a HelloConexa snapshot using Rich tables and panels."""

    banner = Text()
    banner.append("Hello Conexa", style="bold bright_cyan")
    banner.append("\nTheben CONEXA 3.0 · Live-Momentaufnahme", style="dim")
    console.print(Panel.fit(banner, border_style="cyan", padding=(0, 2)))

    meters = sorted({row.meter for row in snapshot.measurements})
    meta = Table.grid(padding=(0, 2))
    meta.add_column(style="dim", no_wrap=True)
    meta.add_column(style="bold")
    meta.add_row("Gateway", snapshot.gateway_id)
    meta.add_row("Firmware", snapshot.firmware)
    meta.add_row("Zähler", ", ".join(meters) or "—")
    meta.add_row("Konten", f"{snapshot.connected_accounts} von {snapshot.total_accounts} verbunden")
    meta.add_row("Abfrage", snapshot.queried_at.astimezone().strftime("%d.%m.%Y %H:%M:%S %z"))
    console.print(meta)
    console.print()

    grouped: dict[str, list[HelloMeasurement]] = defaultdict(list)
    for row in snapshot.measurements:
        grouped[row.meter].append(row)
    for meter, measurements in grouped.items():
        table = Table(
            title=f"Zähler {meter}",
            title_style="bold green",
            box=box.ROUNDED,
            header_style="bold cyan",
            border_style="cyan",
            expand=True,
            padding=(0, 1),
        )
        table.add_column("OBIS", no_wrap=True)
        table.add_column("Bezeichnung")
        table.add_column("Wert", justify="right", no_wrap=True)
        table.add_column("Erfassung", no_wrap=True)
        table.add_column("TAF", justify="center", no_wrap=True)
        table.add_column("Konto", justify="center", no_wrap=True)
        for row in measurements:
            table.add_row(
                Text.assemble((row.short_obis, "bold"), "\n", (row.obis, "dim")),
                row.name,
                row.value_with_unit,
                _format_capture_time(row.captured),
                row.taf,
                ", ".join(str(account) for account in row.accounts),
            )
        console.print(table)
        console.print()

    _render_timing(snapshot, console)

    if not snapshot.measurements:
        console.print(
            Panel("Keine Messwerte vom Gateway erhalten.", border_style="yellow", title="Hinweis")
        )
    if snapshot.errors:
        error_panel = Panel(
            "\n".join(snapshot.errors),
            title="Probleme",
            border_style="red",
            title_align="left",
        )
        console.print(error_panel)
    console.print(
        "[dim]Quelle: Theben CONEXA 3.0, direkt vom Gateway · Energie in kWh · "
        "Erfassungszeit in lokaler Zeit[/dim]"
    )


def main(argv: Sequence[str] | None = None, *, console: Console | None = None) -> int:
    """CLI entry point for ``hello-conexa`` / ``python hello_conexa.py``."""

    parser = argparse.ArgumentParser(
        prog="hello-conexa",
        description="Theben CONEXA 3.0 auslesen und die letzten Messwerte schön anzeigen.",
    )
    parser.parse_args(argv)
    active_console = console or Console()

    try:
        clients = create_clients_from_env()
    except (ConexaClientError, ValueError) as exc:
        active_console.print(Panel(str(exc), title="Konfiguration", border_style="red"))
        return 2

    with ExitStack() as stack:
        for client in clients:
            stack.enter_context(client)
        snapshot = collect_snapshot(clients)
    render_snapshot(snapshot, active_console)
    return 0 if snapshot.connected_accounts == len(clients) and not snapshot.errors else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
