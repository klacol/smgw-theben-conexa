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
    "FirmwareInfo",
    "LogEntry",
    "LogLevel",
    "Meter",
    "OBIS_BYTE_LENGTH",
    "ObisCodeParts",
    "Reading",
    "SmgwInfo",
    "ThebenDigestAuth",
    "UsagePoint",
    "UsagePointInfo",
    "__version__",
    "create_client_from_env",
    "create_clients_from_env",
    "group_usage_points_by_meter",
    "obis_from_bytes",
    "obis_to_bytes",
    "parse_obis_code",
    "select_active_usage_points",
    "select_preferred_usage_points",
]

_ASYNC_EXPORTS = {
    "AsyncConexaClient",
    "ThebenHttpxDigestAuth",
    "create_async_clients_from_env",
}


def __getattr__(name: str) -> Any:
    if name in _ASYNC_EXPORTS:
        from . import async_client

        return getattr(async_client, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
