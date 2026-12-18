"""Typed models for the responses of the CONEXA IF_GW_CON interface."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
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


@dataclass
class UsagePointInfo:
    """Detailed information for one tariff usage point."""

    usage_point_id: str
    usage_point_name: str
    taf_profile: str
    transparency_bit: str
    emts: list[str]
    databases: list[dict[str, Any]]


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
    "select_active_usage_points",
]
