"""Python client for Theben CONEXA 3.0 Smart Meter Gateways."""

from typing import Any

from ._version import __version__
from .auth import ThebenDigestAuth
from .client import ConexaClient, create_client_from_env, create_clients_from_env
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
from .measurement import (
    DLMS_UNITS,
    UnitInfo,
    display_unit_name,
    dlms_unit_name,
    scale_reading,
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
from .obis import (
    OBIS_BYTE_LENGTH,
    ObisCodeParts,
    obis_from_bytes,
    obis_to_bytes,
    parse_obis_code,
)
from .obis_catalog import (
    MEDIUM_LABELS,
    OBIS_CODE_DEFINITIONS,
    EnergyDirection,
    Medium,
    ObisCodeDefinition,
    ObisCodeType,
    lookup_obis_code,
    medium_from_obis_code,
)
from .timings import RequestTiming, TimingSummary, summarize_timings

__all__ = [
    "BillingPeriod",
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
    "DLMS_UNITS",
    "EnergyDirection",
    "FirmwareInfo",
    "LogEntry",
    "LogLevel",
    "Meter",
    "Medium",
    "MEDIUM_LABELS",
    "OBIS_CODE_DEFINITIONS",
    "OBIS_BYTE_LENGTH",
    "ObisCodeDefinition",
    "ObisCodeParts",
    "ObisCodeType",
    "Reading",
    "ReadingChunk",
    "RequestTiming",
    "SmgwInfo",
    "ThebenDigestAuth",
    "TimingSummary",
    "UnitInfo",
    "UsagePoint",
    "UsagePointInfo",
    "__version__",
    "create_client_from_env",
    "create_clients_from_env",
    "collect_readings",
    "dlms_unit_name",
    "display_unit_name",
    "group_usage_points_by_meter",
    "iter_readings",
    "iter_time_windows",
    "lookup_obis_code",
    "medium_from_obis_code",
    "merge_channel_readings",
    "obis_from_bytes",
    "obis_to_bytes",
    "parse_obis_code",
    "scale_reading",
    "select_active_usage_points",
    "select_preferred_usage_points",
    "summarize_timings",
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
