"""Python client for Theben CONEXA 3.0 Smart Meter Gateways."""

from typing import Any

from obis_parser import OBIS, DLMSUnit, OBISMedium, UnitValidation

from ._version import __version__
from .auth import ThebenDigestAuth
from .client import (
    ConexaClient,
    create_client,
    create_client_from_env,
    create_clients,
    create_clients_from_env,
)
from .discovery import (
    AccountDiscovery,
    DiscoveredChannel,
    DiscoveredUsagePoint,
    GatewayDiscovery,
    discover_gateway,
)
from .exceptions import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaClientError,
    ConexaNetworkError,
    ConexaProtocolError,
)
from .history import (
    ReadingChunk,
    collect_readings,
    iter_readings,
    iter_time_windows,
    merge_channel_readings,
)
from .models import (
    BillingPeriod,
    Certificate,
    Channel,
    ChannelReadings,
    DatabaseType,
    FirmwareInfo,
    LogEntry,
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
from .taf import TAF_NAMES, taf_name
from .timings import RequestTiming, TimingSummary, summarize_timings
from .units import display_unit_name, dlms_unit_name, scale_reading

__all__ = [
    "BillingPeriod",
    "AccountDiscovery",
    "Certificate",
    "Channel",
    "ChannelReadings",
    "ConexaAPIError",
    "ConexaAuthenticationError",
    "ConexaClient",
    "ConexaClientError",
    "ConexaNetworkError",
    "ConexaProtocolError",
    "DatabaseType",
    "DLMSUnit",
    "DiscoveredChannel",
    "DiscoveredUsagePoint",
    "FirmwareInfo",
    "GatewayDiscovery",
    "LogEntry",
    "LogLevel",
    "Meter",
    "OBIS",
    "OBISMedium",
    "Reading",
    "ReadingChunk",
    "RequestTiming",
    "SmgwInfo",
    "TAF_NAMES",
    "ThebenDigestAuth",
    "TimingSummary",
    "UnitValidation",
    "UsagePoint",
    "UsagePointInfo",
    "__version__",
    "create_client",
    "create_client_from_env",
    "create_clients",
    "create_clients_from_env",
    "collect_readings",
    "dlms_unit_name",
    "display_unit_name",
    "discover_gateway",
    "group_usage_points_by_meter",
    "iter_readings",
    "iter_time_windows",
    "merge_channel_readings",
    "scale_reading",
    "select_active_usage_points",
    "select_preferred_usage_points",
    "summarize_timings",
    "taf_name",
]

_ASYNC_EXPORTS = {
    "AsyncConexaClient",
    "ThebenHttpxDigestAuth",
    "create_async_clients_from_env",
}

_VDE_EXPORTS = {
    "build_vde_usage_points",
    "fetch_vde_usage_points",
    "fetch_vde_xml",
    "render_vde_xml",
    "to_vde_xml",
}


def __getattr__(name: str) -> Any:
    if name in _ASYNC_EXPORTS:
        from . import async_client

        return getattr(async_client, name)
    if name in _VDE_EXPORTS:
        from . import vde

        return getattr(vde, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
