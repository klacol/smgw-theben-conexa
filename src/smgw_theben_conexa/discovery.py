"""Read-only discovery of the data a user is allowed to see on the gateway."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from obis_parser import OBIS

from .client import ConexaClient
from .exceptions import ConexaClientError
from .formatting import display_value, format_scale_factor
from .models import Channel, ChannelReadings, DatabaseType, Meter, Reading
from .taf import taf_name
from .units import dlms_unit_name


@dataclass(frozen=True, slots=True)
class DiscoveredChannel:
    """Fully resolved channel metadata and optional latest origin value."""

    database: str
    medium: str
    obis: str
    name: str
    unit: str
    factor: str
    source_obis: str
    unit_code: str
    scaler: str
    display_value: str | None = None
    raw_value: str | None = None
    captured_at: str | None = None


@dataclass(slots=True)
class DiscoveredUsagePoint:
    """One tariff usage point with its visible meters and OBIS channels."""

    usage_point_id: str
    usage_point_name: str
    taf_number: str
    taf_state: str
    is_running: bool
    meters: tuple[Meter, ...]
    taf_description: str | None = None
    channels: tuple[DiscoveredChannel, ...] = ()
    errors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class AccountDiscovery:
    """Usage points discoverable with one credential set."""

    account: int
    username: str | None
    usage_points: list[DiscoveredUsagePoint] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GatewayDiscovery:
    """Discovery result for all supplied credentials of one gateway."""

    accounts: list[AccountDiscovery] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(
            account.errors or any(point.errors for point in account.usage_points)
            for account in self.accounts
        )


def _resolve_channel(channel: Channel, reading: Reading | None) -> DiscoveredChannel:
    parsed = OBIS.parse(channel.obis)
    if parsed is None:
        obis = channel.obis
        medium = "—"
        name = "Unbekannter OBIS-Code"
    else:
        obis = parsed.canonical
        medium = str(parsed.medium)
        name = parsed.name

    display: str | None = None
    if reading is not None:
        value, value_unit = display_value(
            reading.value,
            channel.scaler or "0",
            channel.unit,
        )
        display = f"{value} {value_unit}".strip()

    unit = dlms_unit_name(channel.unit) or (f"Code {channel.unit}" if channel.unit else "—")
    return DiscoveredChannel(
        database=channel.database,
        medium=medium,
        obis=obis,
        name=name,
        unit=unit,
        factor=format_scale_factor(channel.scaler),
        source_obis=channel.obis,
        unit_code=channel.unit,
        scaler=channel.scaler,
        display_value=display,
        raw_value=reading.value if reading is not None else None,
        captured_at=reading.capture_time if reading is not None else None,
    )


def discover_gateway(
    clients: Sequence[ConexaClient],
    *,
    connect: bool = False,
    read_latest: bool = False,
) -> GatewayDiscovery:
    """Discover visible usage points, meters and OBIS channels per account.

    By default the clients must already be connected. With ``connect=True`` the
    function calls ``connect(check_ping=False)`` first. With ``read_latest=True``
    the latest origin readings are fetched for each usage point as well.
    Discovery is read-only and reports errors per account or usage point so one
    inaccessible resource does not abort the remaining result.
    """

    result = GatewayDiscovery()
    for account_number, client in enumerate(clients, start=1):
        account = AccountDiscovery(account=account_number, username=client.username)
        result.accounts.append(account)
        if connect and not getattr(client, "is_connected", False):
            try:
                client.connect(check_ping=False)
            except ConexaClientError as exc:
                account.errors.append(f"connect: {exc}")
                continue
        try:
            points = client.get_user_info()
        except ConexaClientError as exc:
            account.errors.append(f"user-info: {exc}")
            continue

        for point in points:
            discovered = DiscoveredUsagePoint(
                usage_point_id=point.usage_point_id,
                usage_point_name=point.usage_point_name,
                taf_number=point.taf_number,
                taf_state=point.taf_state,
                is_running=point.is_running,
                meters=tuple(point.meter),
                taf_description=taf_name(point.taf_number),
            )
            account.usage_points.append(discovered)
            try:
                details = client.get_usage_point_info(point.usage_point_id)
            except ConexaClientError as exc:
                discovered.errors.append(f"usage-point-info: {exc}")
                continue
            channels = tuple(details.channels())
            latest_readings: tuple[ChannelReadings, ...] = ()
            if read_latest:
                origin_obis = list(
                    dict.fromkeys(
                        channel.obis
                        for channel in channels
                        if channel.database == DatabaseType.ORIGIN.value
                    )
                )
                if origin_obis:
                    try:
                        latest_readings = tuple(
                            client.get_readings(
                                point.usage_point_id,
                                DatabaseType.ORIGIN,
                                channels=origin_obis,
                                last_reading=True,
                            )
                        )
                    except ConexaClientError as exc:
                        discovered.errors.append(f"readings: {exc}")
            latest_by_obis = {
                channel_readings.obis: channel_readings.readings[0]
                for channel_readings in latest_readings
                if channel_readings.readings
            }
            discovered.channels = tuple(
                _resolve_channel(
                    channel,
                    latest_by_obis.get(channel.obis)
                    if channel.database == DatabaseType.ORIGIN.value
                    else None,
                )
                for channel in channels
            )

    return result


__all__ = [
    "AccountDiscovery",
    "DiscoveredChannel",
    "DiscoveredUsagePoint",
    "GatewayDiscovery",
    "discover_gateway",
]
