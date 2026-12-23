"""HelloConexa: read live values and render a compact console snapshot."""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Sequence
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

from obis_parser import OBIS

from .client import ConexaClient, create_clients_from_env
from .discovery import GatewayDiscovery, discover_gateway
from .exceptions import ConexaClientError
from .formatting import display_value as _display_value
from .history import collect_readings
from .models import DatabaseType
from .timings import RequestTiming
from .units import dlms_unit_name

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


@dataclass(frozen=True, slots=True)
class HelloOptions:
    """Optional query settings for one HelloConexa snapshot."""

    database: DatabaseType = DatabaseType.ORIGIN
    all_tariffs: bool = False
    tariffs: frozenset[str] = frozenset()
    history: bool = False
    from_time: str | None = None
    to_time: str | None = None
    obis_filters: tuple[str, ...] = ()
    raw: bool = False
    log_count: int | None = None


@dataclass(slots=True)
class HelloLogEntry:
    """One gateway log entry shown by HelloConexa."""

    account: int
    time: str
    level: str
    message: str


@dataclass(slots=True)
class HelloSnapshot:
    """Everything HelloConexa knows after one polling run."""

    queried_at: datetime
    gateway_id: str = "—"
    firmware: str = "—"
    connected_accounts: int = 0
    total_accounts: int = 0
    measurements: list[HelloMeasurement] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    timings: list[RequestTiming] = field(default_factory=list)
    duration_seconds: float = 0.0
    log_entries: list[HelloLogEntry] = field(default_factory=list)
    self_test_triggered: bool | None = None
    database: str = DatabaseType.ORIGIN.value
    reading_scope: str = "letzter Wert"
    raw: bool = False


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
    obis = OBIS.parse(raw)
    if obis is None:
        return raw, "Unbekannter OBIS-Code"
    return f"{obis.c}.{obis.d}.{obis.e}", obis.name


def _obis_hex(obis: OBIS) -> str:
    f_value = 255 if obis.f is None else obis.f
    raw = bytes((int(obis.a), obis.b, obis.c, obis.d, obis.e, f_value))
    return raw.hex()


def _display_raw(raw_value: str, unit_code: str) -> tuple[str, str]:
    """Return the unscaled reading and its raw DLMS unit symbol."""

    unit = dlms_unit_name(unit_code) or (f"Code {unit_code}" if unit_code else "")
    return raw_value, unit


def _normalize_obis_filters(filters: Sequence[str]) -> frozenset[str]:
    """Accept short, full and hex OBIS notation as equivalent filter values."""

    normalized: set[str] = set()
    for raw in filters:
        candidate = raw.strip().lower()
        if not candidate:
            continue
        normalized.add(candidate)
        parsed = OBIS.parse(raw)
        if parsed is None:
            continue
        normalized.add(f"{parsed.c}.{parsed.d}.{parsed.e}".lower())
        normalized.add(_obis_hex(parsed).lower())
    return frozenset(normalized)


def _matches_obis(obis: str, normalized_filters: frozenset[str]) -> bool:
    if not normalized_filters:
        return True
    if obis.lower() in normalized_filters:
        return True
    parsed = OBIS.parse(obis)
    if parsed is None:
        return False
    return f"{parsed.c}.{parsed.d}.{parsed.e}".lower() in normalized_filters


def collect_snapshot(
    clients: Sequence[ConexaClient],
    *,
    options: HelloOptions | None = None,
) -> HelloSnapshot:
    """Connect sequentially and read the selected values from each active point."""

    started = perf_counter()
    options = options or HelloOptions()
    if (options.from_time is None) != (options.to_time is None):
        msg = "from_time and to_time must be supplied together"
        raise ValueError(msg)
    if options.history and options.from_time is not None and options.to_time is not None:
        reading_scope = f"{options.from_time} bis {options.to_time}"
    elif options.history:
        reading_scope = "letzte 24 Stunden"
    else:
        reading_scope = "letzter Wert"
    normalized_filters = _normalize_obis_filters(options.obis_filters)
    initial_timing_counts = [len(getattr(client, "timings", [])) for client in clients]
    snapshot = HelloSnapshot(
        queried_at=datetime.now().astimezone(),
        total_accounts=len(clients),
        database=options.database.value,
        reading_scope=reading_scope,
        raw=options.raw,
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

        if options.log_count is not None:
            try:
                log_entries = client.get_log(count=options.log_count)
            except ConexaClientError as exc:
                snapshot.errors.append(f"Konto {account}: {exc}")
            else:
                snapshot.log_entries.extend(
                    HelloLogEntry(
                        account=account,
                        time=entry.time,
                        level=entry.level,
                        message=entry.message,
                    )
                    for entry in log_entries
                )

        try:
            if options.all_tariffs or options.tariffs:
                points = client.get_active_usage_points()
            else:
                points = client.get_preferred_usage_points()
        except ConexaClientError as exc:
            snapshot.errors.append(f"Konto {account}: {exc}")
            continue

        for point in points:
            if options.tariffs and point.taf_number not in options.tariffs:
                continue
            try:
                details = client.get_usage_point_info(point.usage_point_id, options.database)
            except ConexaClientError as exc:
                snapshot.errors.append(f"Konto {account}: {exc}")
                continue

            channels = [
                channel
                for channel in details.channels(options.database)
                if channel.obis and _matches_obis(channel.obis, normalized_filters)
            ]
            if normalized_filters and not channels:
                continue

            by_obis: dict[str, list[Any]] = defaultdict(list)
            for channel in channels:
                by_obis[channel.obis].append(channel)
            requested = list(dict.fromkeys(channel.obis for channel in channels if channel.obis))
            try:
                if (
                    options.history
                    and options.from_time is not None
                    and options.to_time is not None
                ):
                    readings = collect_readings(
                        client,
                        point.usage_point_id,
                        options.database,
                        requested or None,
                        fromtime=options.from_time,
                        totime=options.to_time,
                    )
                else:
                    readings = client.get_readings(
                        point.usage_point_id,
                        options.database,
                        channels=requested or None,
                        last_reading=not options.history,
                    )
            except (ConexaClientError, ValueError) as exc:
                snapshot.errors.append(f"Konto {account}: {exc}")
                continue

            meter = ", ".join(item.meter_id for item in point.meter) or "—"
            for channel_readings in readings:
                if normalized_filters and not _matches_obis(
                    channel_readings.obis, normalized_filters
                ):
                    continue
                metadata = by_obis.get(channel_readings.obis, [None])[0]
                short_obis, name = _obis_details(channel_readings.obis)
                for reading in channel_readings.readings:
                    unit_code = metadata.unit if metadata is not None else ""
                    if options.raw:
                        value, unit = _display_raw(reading.value, unit_code)
                    else:
                        value, unit = _display_value(
                            reading.value,
                            metadata.scaler if metadata is not None else "0",
                            unit_code,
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


def _render_log(snapshot: HelloSnapshot, console: Console) -> None:
    if not snapshot.log_entries:
        return

    table = Table(
        title="Logbuch",
        title_style="bold yellow",
        box=box.ROUNDED,
        header_style="bold yellow",
        border_style="yellow",
        expand=True,
        padding=(0, 1),
    )
    table.add_column("Konto", justify="center", no_wrap=True)
    table.add_column("Zeit", no_wrap=True)
    table.add_column("Level", no_wrap=True)
    table.add_column("Meldung")
    for entry in snapshot.log_entries:
        table.add_row(
            str(entry.account),
            _format_capture_time(entry.time),
            entry.level,
            entry.message,
        )
    console.print(table)
    console.print()


def render_discovery(discovery: GatewayDiscovery, console: Console) -> None:
    """Print the visible usage points and channels per account."""

    banner = Text()
    banner.append("Conexa Discovery", style="bold bright_cyan")
    banner.append("\nSichtbare Zähler und OBIS-Kanäle je Zugangsdatensatz", style="dim")
    console.print(Panel.fit(banner, border_style="cyan", padding=(0, 2)))
    console.print(
        "[dim]Faktor: Rohwert × Faktor = Wert in der angegebenen Einheit "
        "(z. B. 0,1 × Rohwert = Wh).[/dim]\n"
    )

    for account in discovery.accounts:
        console.print(
            f"[bold]Konto {account.account}[/bold] · {account.username or 'ohne Benutzer'}"
        )
        if account.errors:
            console.print(Panel("\n".join(account.errors), title="Probleme", border_style="red"))
        if not account.usage_points:
            console.print("[yellow]Keine sichtbaren Usage Points.[/yellow]\n")
            continue

        for point in account.usage_points:
            meters = ", ".join(meter.meter_id for meter in point.meters) or "—"
            point_heading = Text()
            point_heading.append(f"TAF {point.taf_number}", style="bold cyan")
            if point.taf_description:
                point_heading.append(f" · {point.taf_description}")
            point_heading.append(f" · {point.taf_state}")
            point_heading.append(f" · Zähler: {meters}", style="dim")
            console.print(point_heading)
            if point.errors:
                console.print(Panel("\n".join(point.errors), title="Probleme", border_style="red"))
            if not point.channels:
                console.print("[yellow]Keine Kanäle gemeldet.[/yellow]\n")
                continue

            table = Table(
                box=box.ROUNDED,
                header_style="bold cyan",
                border_style="cyan",
                expand=True,
                padding=(0, 1),
            )
            table.add_column("Datenbank", no_wrap=True)
            table.add_column("Medium", no_wrap=True)
            table.add_column("OBIS", no_wrap=True)
            table.add_column("Bezeichnung")
            table.add_column("Wert (origin)", justify="right", no_wrap=True)
            table.add_column("Einheit", no_wrap=True)
            table.add_column("Faktor (Rohwert -> Einheit)", justify="right", no_wrap=True)
            for channel in point.channels:
                table.add_row(
                    channel.database,
                    channel.medium,
                    channel.obis,
                    channel.name,
                    channel.display_value or "—",
                    channel.unit,
                    channel.factor,
                )
            console.print(table)
            console.print()


def render_snapshot(
    snapshot: HelloSnapshot,
    console: Console,
    *,
    show_timings: bool = True,
) -> None:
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
    meta.add_row("Datenbank", snapshot.database)
    meta.add_row("Zeitraum", snapshot.reading_scope)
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

    _render_log(snapshot, console)
    if snapshot.self_test_triggered is True:
        console.print(
            Panel(
                "Der Gateway-Selbsttest wurde ausgelöst.",
                title="Selbsttest",
                border_style="yellow",
            )
        )
        console.print()
    if show_timings:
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
    value_note = "Rohwerte ohne Scaler" if snapshot.raw else "Energie in kWh"
    console.print(
        f"[dim]Quelle: Theben CONEXA 3.0, direkt vom Gateway · {value_note} · "
        "Erfassungszeit in lokaler Zeit[/dim]"
    )


def _positive_int(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        msg = f"ungültige positive Zahl: {raw!r}"
        raise argparse.ArgumentTypeError(msg) from exc
    if value <= 0:
        msg = f"ungültige positive Zahl: {raw!r}"
        raise argparse.ArgumentTypeError(msg)
    return value


def _run_self_test(clients: Sequence[ConexaClient], snapshot: HelloSnapshot) -> None:
    if not clients or snapshot.connected_accounts == 0:
        snapshot.self_test_triggered = False
        snapshot.errors.append("Selbsttest: kein verbundenes Konto")
        return
    client = next(
        (candidate for candidate in clients if getattr(candidate, "is_connected", False)),
        clients[0],
    )
    try:
        client.trigger_self_test()
    except ConexaClientError as exc:
        snapshot.self_test_triggered = False
        snapshot.errors.append(f"Selbsttest: {exc}")
    else:
        snapshot.self_test_triggered = True


def main(argv: Sequence[str] | None = None, *, console: Console | None = None) -> int:
    """CLI entry point for ``hello-conexa`` / ``python hello_conexa.py``."""

    parser = argparse.ArgumentParser(
        prog="hello-conexa",
        description=(
            "Theben CONEXA 3.0 auslesen und aktuelle oder historische Messwerte "
            "übersichtlich anzeigen."
        ),
        epilog=(
            "Ersteinrichtung: .env.example als .env kopieren und darin "
            "CONEXA_IP_ADDRESS sowie mindestens CONEXA_USERNAME1 und "
            "CONEXA_PASSWORD1 eintragen."
        ),
    )
    parser.add_argument(
        "--database",
        choices=[database.value for database in DatabaseType],
        default=DatabaseType.ORIGIN.value,
        help="Messdatenbank (Standard: origin).",
    )
    parser.add_argument(
        "--all-taf",
        action="store_true",
        help="Alle aktiven Tarifanwendungsfälle statt nur den bevorzugten je Zähler lesen.",
    )
    parser.add_argument(
        "--taf",
        action="append",
        default=[],
        metavar="TAF",
        help="Nur aktive Usage Points mit dieser TAF-Nummer lesen (mehrfach angebbar).",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="Alle Messwerte statt nur den letzten Wert lesen (ohne Zeitraum: letzte 24 Stunden).",
    )
    parser.add_argument(
        "--from",
        dest="from_time",
        metavar="ISO-ZEIT",
        help="Historischer Beginn, z. B. 2026-01-01T00:00:00Z (benötigt --to).",
    )
    parser.add_argument(
        "--to",
        dest="to_time",
        metavar="ISO-ZEIT",
        help="Historisches Ende, z. B. 2026-01-31T23:59:59Z (benötigt --from).",
    )
    parser.add_argument(
        "--obis",
        nargs="+",
        action="extend",
        default=[],
        metavar="OBIS",
        help="Nur diese OBIS-Codes lesen (Kurz-, Voll- oder Hexform; mehrere möglich).",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Rohwerte ohne Scaler-Umrechnung anzeigen.",
    )
    parser.add_argument(
        "--log",
        dest="log_count",
        nargs="?",
        const=20,
        type=_positive_int,
        metavar="N",
        help="Die letzten N Gateway-Logbucheinträge anzeigen (ohne N: 20).",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Gateway-Selbsttest auslösen (schreibt ins Log; höchstens einmal alle 10 Minuten).",
    )
    parser.add_argument(
        "--no-timings",
        action="store_true",
        help="Das Zeitprofil am Ende nicht anzeigen.",
    )
    parser.add_argument(
        "--discover",
        action="store_true",
        help="Sichtbare Usage Points, Zähler, OBIS-Kanäle und letzte Origin-Werte anzeigen.",
    )
    arguments = parser.parse_args(argv)
    if (arguments.from_time is None) != (arguments.to_time is None):
        parser.error("--from und --to müssen gemeinsam angegeben werden")

    options = HelloOptions(
        database=DatabaseType(arguments.database),
        all_tariffs=arguments.all_taf,
        tariffs=frozenset(arguments.taf),
        history=arguments.history or arguments.from_time is not None,
        from_time=arguments.from_time,
        to_time=arguments.to_time,
        obis_filters=tuple(arguments.obis),
        raw=arguments.raw,
        log_count=arguments.log_count,
    )
    active_console = console or Console()

    try:
        clients = create_clients_from_env()
    except (ConexaClientError, ValueError) as exc:
        active_console.print(Panel(str(exc), title="Konfiguration", border_style="red"))
        return 2

    with ExitStack() as stack:
        for client in clients:
            stack.enter_context(client)
        if arguments.discover:
            discovery = discover_gateway(clients, connect=True, read_latest=True)
            render_discovery(discovery, active_console)
            return 0 if not discovery.has_errors else 1
        snapshot = collect_snapshot(clients, options=options)
        if arguments.self_test:
            _run_self_test(clients, snapshot)
    render_snapshot(
        snapshot,
        active_console,
        show_timings=not arguments.no_timings,
    )
    return 0 if snapshot.connected_accounts == len(clients) and not snapshot.errors else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
