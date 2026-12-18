"""Typed models for the responses of the CONEXA IF_GW_CON interface."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, StrEnum
from typing import Any


class DatabaseType(StrEnum):
    """Supported measurement databases (IF_GW_CON, A-2.6)."""

    ORIGIN = "origin"
    DERIVED = "derived"
    CALCULATED = "calculated"  # only available for TAF 2
    DAILY = "daily"


class LogLevel(int, Enum):
    """Severity values of the gateway logbook."""

    INFORMATIONAL = 1
    WARNING = 2
    ERROR = 3
    ALERT = 4


@dataclass
class FirmwareInfo:
    """Firmware information of the gateway."""

    component: str
    version: str
    hash: str


@dataclass
class Certificate:
    """Legacy certificate helper kept for backwards compatibility."""

    cert_index: str | None = None
    tls: str | None = None
    sig: str | None = None
    sub_ca: str | None = None


@dataclass
class SmgwInfo:
    """Gateway information returned by ``smgw-info``."""

    smgw_id: str
    smgw_state: str
    smgw_time: str
    firmware_info: FirmwareInfo
    certificates: dict[str, Any]
    version: str = ""
    elapsed_time: str = ""


@dataclass
class BillingPeriod:
    """One billing period of a tariff usage point."""

    start_time: str
    end_time: str


@dataclass
class Meter:
    """Meter reference of a tariff usage point."""

    meter_id: str


@dataclass
class UsagePoint:
    """A tariff usage point (Tarifanwendungsfall)."""

    usage_point_id: str
    usage_point_name: str
    metering_point_id: str
    taf_number: str
    taf_state: str
    start_time: str
    end_time: str
    capture_time: str
    delivery_id: str
    on_demand_profile_configured: str
    billing_periods: list[BillingPeriod]
    meter: list[Meter]

    @property
    def is_running(self) -> bool:
        """Whether the gateway reports this tariff as active."""

        return self.taf_state == "running"


@dataclass
class Channel:
    """Measurement channel metadata."""

    obis: str
    scaler: str
    unit: str
    database: str = ""


@dataclass
class UsagePointInfo:
    """Detailed information for one tariff usage point."""

    usage_point_id: str
    usage_point_name: str
    taf_profile: str
    transparency_bit: str
    emts: list[str]
    databases: list[dict[str, Any]]

    def channels(self, database: DatabaseType | str | None = None) -> list[Channel]:
        """Return typed channel definitions for one database (or all databases).

        OBIS codes are deliberately treated as opaque strings; the library does
        not restrict them to a fixed set such as import/export.
        """

        selected = database.value if isinstance(database, DatabaseType) else database
        result: list[Channel] = []
        for raw_database in self.databases:
            name = str(raw_database.get("database", ""))
            if selected is not None and name != selected:
                continue
            raw_channels = raw_database.get("channels", [])
            if not isinstance(raw_channels, list):
                continue
            for raw_channel in raw_channels:
                if not isinstance(raw_channel, Mapping):
                    continue
                result.append(
                    Channel(
                        obis=str(raw_channel.get("obis", "")),
                        scaler=str(raw_channel.get("scaler", "")),
                        unit=str(raw_channel.get("unit", "")),
                        database=name,
                    )
                )
        return result


@dataclass
class LogEntry:
    """One entry of the gateway logbook."""

    index: str
    record_number: str
    event_id: str
    event_sub_id: str
    level: str
    outcome: str
    vendor_id: str
    subject_identity: str
    user_identity: str
    time: str
    message: str
    version: str


@dataclass
class Reading:
    """One raw reading as reported by the gateway."""

    capture_time: str
    target_time: str
    value: str
    cosem_status: str
    meter_status: str
    smgw_status: str
    owner_number: str
    signature: str | None = None

    def scaled_value(self, scaler: int | str, *, unit_code: int | str | None = None) -> Decimal:
        """Return this reading's value with scaler and optional display unit applied."""

        from .measurement import scale_reading

        return scale_reading(self.value, scaler, unit_code=unit_code)


@dataclass
class ChannelReadings:
    """All readings of one channel."""

    obis: str
    readings: list[Reading]


def select_active_usage_points(points: Iterable[UsagePoint]) -> list[UsagePoint]:
    """
    Return running usage points, preferring TAF 7.

    This mirrors the proven selection logic of the Home Assistant integration and
    the EnergyManager C# client. Other running tariffs follow in their original
    order. Inactive tariffs (``ready``/``archive``) are excluded.
    """

    running = [point for point in points if point.is_running]
    preferred = [point for point in running if point.taf_number == "7"]
    remaining = [point for point in running if point.taf_number != "7"]
    return preferred + remaining


def group_usage_points_by_meter(
    points: Iterable[UsagePoint],
) -> dict[str, list[UsagePoint]]:
    """Group usage points by each meter they reference.

    A gateway may expose more than one meter, and a usage point may reference
    several meters. The returned mapping therefore keeps all usage points per
    meter and never assumes "one gateway == one meter".
    """

    grouped: dict[str, list[UsagePoint]] = {}
    for point in points:
        for meter in point.meter:
            grouped.setdefault(meter.meter_id, []).append(point)
    return grouped


def select_preferred_usage_points(points: Iterable[UsagePoint]) -> list[UsagePoint]:
    """Select one preferred reading view per meter.

    For each meter, running TAF 7 usage points win over other running tariffs.
    On the real test gateway TAF 1 and TAF 7 expose the same reading; using this
    helper avoids counting the same channel twice. Other meters in the same
    gateway are considered independently.
    """

    ordered = list(points)
    grouped = group_usage_points_by_meter(ordered)
    selected_ids: set[int] = set()

    for meter_points in grouped.values():
        running = [point for point in meter_points if point.is_running]
        taf7 = [point for point in running if point.taf_number == "7"]
        for point in taf7 or running:
            selected_ids.add(id(point))

    # A usage point without meter metadata cannot be grouped; keep it visible
    # using the global TAF 7 preference rather than silently dropping it.
    ungrouped_running = [point for point in ordered if point.is_running and not point.meter]
    if ungrouped_running:
        taf7 = [point for point in ungrouped_running if point.taf_number == "7"]
        for point in taf7 or ungrouped_running:
            selected_ids.add(id(point))

    return [point for point in ordered if id(point) in selected_ids]


__all__ = [
    "BillingPeriod",
    "Certificate",
    "Channel",
    "ChannelReadings",
    "DatabaseType",
    "FirmwareInfo",
    "LogEntry",
    "LogLevel",
    "Meter",
    "Reading",
    "SmgwInfo",
    "UsagePoint",
    "UsagePointInfo",
    "group_usage_points_by_meter",
    "select_active_usage_points",
    "select_preferred_usage_points",
]
