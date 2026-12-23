"""Client for the Theben CONEXA 3.0 Smart Meter Gateway (IF_GW_CON)."""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import platform
import re
import socket
import ssl
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

import requests

from ._transport import TimingHTTPAdapter, TLSAdapter, build_ssl_context
from ._version import __version__
from .auth import ThebenDigestAuth
from .exceptions import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaNetworkError,
    ConexaProtocolError,
)
from .models import (
    BillingPeriod,
    ChannelReadings,
    DatabaseType,
    FirmwareInfo,
    LogEntry,
    Meter,
    Reading,
    SmgwInfo,
    UsagePoint,
    UsagePointInfo,
    group_usage_points_by_meter,
    select_active_usage_points,
    select_preferred_usage_points,
)
from .timings import RequestTiming, TimingSummary, summarize_timings

logger = logging.getLogger(__name__)

DEFAULT_PORT = 443
DEFAULT_TIMEOUT = 30.0
DEFAULT_API_PATH = "/smgw/m2m/"
MAX_READING_RANGE = timedelta(days=31)
DEFAULT_READING_LOOKBACK = timedelta(hours=24)
MAX_LOG_COUNT = 1500

# Windows ping can exit with 0 when its reply is "Destination Host Unreachable".
# A real echo reply includes a TTL, independent of the Windows display language.
_PING_REPLY_TTL = re.compile(r"\bttl\s*[=:]\s*\d+", re.IGNORECASE)

_ALLOWED_LOG_PARAMETERS = {
    (False, False, False, False),
    (True, False, False, False),
    (False, True, False, False),
    (True, True, False, False),
    (False, False, True, False),
    (False, False, False, True),
    (False, False, True, True),
    (True, False, False, True),
    (True, True, False, True),
}

_STATUS_MESSAGES = {
    400: "Invalid request parameters",
    401: "Authentication failed",
    403: "Access denied",
    404: "Resource not found",
    405: "HTTP method not allowed",
    500: "Internal gateway error",
}


def _utcnow() -> datetime:
    """Separate helper to make the default reading window testable."""

    return datetime.now(UTC)


def _default_state_dir() -> Path:
    """Return the per-user directory used for the pinned gateway certificate."""

    candidates = _state_dir_candidates()
    if len(candidates) == 1:  # explicit SMGW_THEBEN_CONEXA_STATE_DIR
        return candidates[0]
    for candidate in candidates:
        if _ensure_state_dir(candidate):
            return candidate
    return candidates[0]


def _state_dir_candidates() -> list[Path]:
    """Return preferred and fallback locations for the TOFU pin.

    The platform-specific user directory stays the first choice. If Python is
    not allowed to write there (for example in a restricted runtime), the
    client falls back to a hidden directory in the current working directory
    and finally to the temporary directory.
    """

    override = os.getenv("SMGW_THEBEN_CONEXA_STATE_DIR")
    if override:
        return [Path(override).expanduser()]

    if os.name == "nt":
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.getenv("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")

    preferred = Path(base) / "smgw-theben-conexa"
    candidates = [
        preferred,
        Path.cwd() / ".smgw-theben-conexa",
        Path(tempfile.gettempdir()) / "smgw-theben-conexa",
    ]
    result: list[Path] = []
    for candidate in candidates:
        if candidate not in result:
            result.append(candidate)
    return result


def _ensure_state_dir(path: Path) -> bool:
    """Create a state directory if needed and verify that it is writable."""

    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write-probe-{os.getpid()}"
        probe.write_text("", encoding="ascii")
        probe.unlink()
    except OSError:
        return False
    return True


def _safe_filename_part(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)


def _host_for_url(host: str) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


def _is_ip_address(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _certificate_dns_sans(cert_file: Path) -> list[str]:
    """Return DNS subjectAltNames from a PEM certificate using CPython's decoder."""

    decode = getattr(getattr(ssl, "_ssl", None), "_test_decode_cert", None)
    if decode is None:  # pragma: no cover - CPython always provides it
        return []
    try:
        decoded = decode(os.fspath(cert_file))
    except (OSError, ValueError, ssl.SSLError):
        return []
    result: list[str] = []
    for entry in decoded.get("subjectAltName", ()):
        if len(entry) == 2 and entry[0] == "DNS" and isinstance(entry[1], str):
            result.append(entry[1])
    return result


def _text(value: Mapping[str, Any], key: str, default: str = "") -> str:
    item = value.get(key, default)
    if item is None:
        return default
    return item if isinstance(item, str) else str(item)


def _expect_mapping(parent: Mapping[str, Any], key: str, context: str) -> Mapping[str, Any]:
    value = parent.get(key)
    if not isinstance(value, Mapping):
        raise ConexaProtocolError(f"Gateway response is missing object '{context}'")
    return value


def _expect_list(
    parent: Mapping[str, Any], key: str, context: str, *, required: bool = True
) -> list[Any]:
    if key not in parent:
        if required:
            raise ConexaProtocolError(f"Gateway response is missing list '{context}'")
        return []
    value = parent[key]
    if value is None:
        if required:
            raise ConexaProtocolError(f"Gateway response field '{context}' is null")
        return []
    if not isinstance(value, list):
        raise ConexaProtocolError(f"Gateway response field '{context}' is not a list")
    return value


def _expect_dict_items(items: list[Any], context: str) -> list[Mapping[str, Any]]:
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise ConexaProtocolError(
                f"Gateway response item '{context}[{index}]' is not an object"
            )
    return items


def _parse_iso_time(value: str | datetime, name: str) -> datetime:
    """Parse an ISO-8601 value and return an aware UTC datetime."""

    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"{name} is not a valid ISO-8601 date/time: {value!r}") from exc
    else:
        raise TypeError(f"{name} must be an ISO-8601 string or datetime")

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value (true/false/1/0)")


def _response_excerpt(response: Any, limit: int = 500) -> str:
    text = getattr(response, "text", "")
    if not isinstance(text, str):
        text = str(text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _parse_gateway_info(data: Mapping[str, Any]) -> SmgwInfo:
    info = _expect_mapping(data, "smgw-info", "smgw-info")
    firmware = _expect_mapping(info, "firmware-info", "smgw-info.firmware-info")
    certificates = info.get("certificates", {})
    if certificates is None:
        certificates = {}
    if not isinstance(certificates, dict):
        raise ConexaProtocolError(
            "Gateway response field 'smgw-info.certificates' is not an object"
        )
    return SmgwInfo(
        smgw_id=_text(info, "smgw-id"),
        smgw_state=_text(info, "smgw-state"),
        smgw_time=_text(info, "smgw-time"),
        firmware_info=FirmwareInfo(
            component=_text(firmware, "component"),
            version=_text(firmware, "version"),
            hash=_text(firmware, "hash"),
        ),
        certificates=certificates,
        version=_text(data, "version"),
        elapsed_time=_text(data, "elapsed-time"),
    )


def _parse_usage_points(data: Mapping[str, Any]) -> list[UsagePoint]:
    root = _expect_mapping(data, "user-info", "user-info")
    raw_points = _expect_list(root, "usage-points", "user-info.usage-points")
    points: list[UsagePoint] = []
    for raw_point in _expect_dict_items(raw_points, "user-info.usage-points"):
        raw_periods = raw_point.get("billing-Periods")
        if raw_periods is None:
            raw_periods = raw_point.get("billing-periods", [])
        if raw_periods is None:
            raw_periods = []
        if not isinstance(raw_periods, list):
            raise ConexaProtocolError(
                "Gateway response field 'usage-points[].billing-Periods' is not a list"
            )
        raw_meters = raw_point.get("meter", [])
        if raw_meters is None:
            raw_meters = []
        if not isinstance(raw_meters, list):
            raise ConexaProtocolError("Gateway response field 'usage-points[].meter' is not a list")

        periods = [
            BillingPeriod(
                start_time=_text(period, "start-time"),
                end_time=_text(period, "end-time"),
            )
            for period in _expect_dict_items(raw_periods, "usage-points[].billing-Periods")
        ]
        meters = [
            Meter(meter_id=_text(meter, "meter-id"))
            for meter in _expect_dict_items(raw_meters, "usage-points[].meter")
        ]
        points.append(
            UsagePoint(
                usage_point_id=_text(raw_point, "usage-point-id"),
                usage_point_name=_text(raw_point, "usage-point-name"),
                metering_point_id=_text(raw_point, "metering-point-id"),
                taf_number=_text(raw_point, "taf-number"),
                taf_state=_text(raw_point, "taf-state"),
                start_time=_text(raw_point, "start-time"),
                end_time=_text(raw_point, "end-time"),
                capture_time=_text(raw_point, "capture-time"),
                delivery_id=_text(raw_point, "delivery-id"),
                on_demand_profile_configured=_text(raw_point, "on-demand-profile-configured"),
                billing_periods=periods,
                meter=meters,
            )
        )
    return points


def _parse_usage_point_info(data: Mapping[str, Any]) -> UsagePointInfo:
    info = _expect_mapping(data, "usage-point-info", "usage-point-info")
    raw_databases = _expect_list(info, "databases", "usage-point-info.databases")
    raw_emts = _expect_list(info, "emts", "usage-point-info.emts")
    return UsagePointInfo(
        usage_point_id=_text(info, "usage-point-id"),
        usage_point_name=_text(info, "usage-point-name"),
        taf_profile=_text(info, "taf-profile"),
        transparency_bit=_text(info, "transparency-bit"),
        emts=[str(item) for item in raw_emts],
        databases=list(_expect_dict_items(raw_databases, "usage-point-info.databases")),
    )


def _validate_log_parameters(
    fromtime: str | datetime | None,
    totime: str | datetime | None,
    fromindex: int | None,
    count: int | None,
) -> None:
    if count is not None and (isinstance(count, bool) or not isinstance(count, int) or count < 1):
        raise ValueError("count must be a positive integer")
    if fromindex is not None and (
        isinstance(fromindex, bool) or not isinstance(fromindex, int) or fromindex < 0
    ):
        raise ValueError("fromindex must be a non-negative integer")

    combination = (
        fromtime is not None,
        totime is not None,
        fromindex is not None,
        count is not None,
    )
    if combination not in _ALLOWED_LOG_PARAMETERS:
        raise ValueError(
            "Invalid combination of log parameters. Allowed are: none, fromtime, "
            "totime, fromtime+totime, fromindex, count, fromindex+count, "
            "fromtime+count and fromtime+totime+count"
        )


def _build_log_parameters(
    fromtime: str | datetime | None,
    totime: str | datetime | None,
    fromindex: int | None,
    count: int | None,
) -> dict[str, Any]:
    _validate_log_parameters(fromtime, totime, fromindex, count)
    params: dict[str, Any] = {}
    if fromtime is not None:
        params["fromtime"] = _iso_z(_parse_iso_time(fromtime, "fromtime"))
    if totime is not None:
        params["totime"] = _iso_z(_parse_iso_time(totime, "totime"))
    if fromindex is not None:
        params["fromindex"] = fromindex
    if count is not None:
        params["count"] = min(count, MAX_LOG_COUNT)
    return params


def _parse_log_entries(data: Mapping[str, Any]) -> list[LogEntry]:
    root = _expect_mapping(data, "log", "log")
    raw_entries = _expect_list(root, "entries", "log.entries")
    return [
        LogEntry(
            index=_text(entry, "index"),
            record_number=_text(entry, "record-number"),
            event_id=_text(entry, "event-id"),
            event_sub_id=_text(entry, "event-sub-id"),
            level=_text(entry, "level"),
            outcome=_text(entry, "outcome"),
            vendor_id=_text(entry, "vendor-id"),
            subject_identity=_text(entry, "subject-identity"),
            user_identity=_text(entry, "user-identity"),
            time=_text(entry, "time"),
            message=_text(entry, "message"),
            version=_text(entry, "version"),
        )
        for entry in _expect_dict_items(raw_entries, "log.entries")
    ]


def _build_readings_parameters(
    usage_point_id: str,
    database: DatabaseType | str,
    channels: Sequence[str] | None,
    last_reading: bool,
    fromtime: str | datetime | None,
    totime: str | datetime | None,
) -> dict[str, Any]:
    if not isinstance(last_reading, bool):
        raise TypeError("last_reading must be a bool")
    db_type = _coerce_database(database)
    params: dict[str, Any] = {
        "usage-point-id": usage_point_id,
        "database": db_type.value,
        "last-reading": last_reading,
    }

    if channels is not None:
        if isinstance(channels, str):
            raise TypeError("channels must be a sequence of OBIS codes, not a string")
        channel_list = list(channels)
        if channel_list:
            for channel in channel_list:
                if not isinstance(channel, str) or not channel.strip():
                    raise ValueError("every channel must be a non-empty OBIS string")
            # The gateway expects the key 'obis'; 'channel' is ignored.
            params["channels"] = [{"obis": channel.strip()} for channel in channel_list]

    if not last_reading:
        if fromtime is None and totime is None:
            end = _utcnow()
            start = end - DEFAULT_READING_LOOKBACK
        elif fromtime is None or totime is None:
            raise ValueError("fromtime and totime must be supplied together")
        else:
            start = _parse_iso_time(fromtime, "fromtime")
            end = _parse_iso_time(totime, "totime")
        if start >= end:
            raise ValueError("fromtime must be earlier than totime")
        if end - start > MAX_READING_RANGE:
            raise ValueError("The requested reading range exceeds 31 days")
        params["fromtime"] = _iso_z(start)
        params["totime"] = _iso_z(end)
    return params


def _parse_channel_readings(data: Mapping[str, Any]) -> list[ChannelReadings]:
    root = _expect_mapping(data, "readings", "readings")
    raw_channels = _expect_list(root, "channels", "readings.channels")
    result: list[ChannelReadings] = []
    for raw_channel in _expect_dict_items(raw_channels, "readings.channels"):
        raw_readings = _expect_list(raw_channel, "readings", "readings.channels[].readings")
        readings = [
            Reading(
                capture_time=_text(reading, "capture-time"),
                target_time=_text(reading, "target-time"),
                value=_text(reading, "value"),
                cosem_status=_text(reading, "cosem-status"),
                meter_status=_text(reading, "meter-status"),
                smgw_status=_text(reading, "smgw-status"),
                owner_number=_text(reading, "owner-number"),
                signature=reading.get("signature"),
            )
            for reading in _expect_dict_items(raw_readings, "readings.channels[].readings")
        ]
        result.append(ChannelReadings(obis=_text(raw_channel, "obis"), readings=readings))
    return result


class ConexaClient:
    """Client for a Theben CONEXA 3.0 Smart Meter Gateway.

    The client speaks HTTPS by default. Pass ``scheme="http"`` only if a
    proxy explicitly terminates TLS and you accept an unencrypted local link.
    """

    def __init__(
        self,
        ip_address: str,
        port: int = DEFAULT_PORT,
        username: str | None = None,
        password: str | None = None,
        cert_file: str | os.PathLike[str] | None = None,
        verify_ssl: bool = True,
        timeout: float = DEFAULT_TIMEOUT,
        *,
        scheme: str = "https",
        api_path: str = DEFAULT_API_PATH,
        server_hostname: str | None = None,
    ) -> None:
        """
        Create a client.

        Args:
            ip_address: Gateway IP address or the DNS name from the certificate SAN.
                For TLS verification the value must match the certificate.
            port: Gateway port (default 443).
            username: Digest username; password must be supplied together with it.
            password: Digest password.
            cert_file: Path to the pinned PEM certificate. If omitted, a per-user
                state directory is used.
            verify_ssl: Verify the pinned gateway certificate and its hostname.
            timeout: Timeout in seconds for network operations.
            scheme: ``"https"`` (default) or explicitly ``"http"``.
            api_path: API path. Defaults to ``/smgw/m2m/``; redirects are followed.
                If a gateway does not redirect reliably, pass the direct path,
                e.g. ``/smgw/m2m/<userid>.sm/json``.
            server_hostname: TLS name (SNI and certificate hostname check) when
                ``ip_address`` is an IP or another address. CONEXA certificates
                usually carry a DNS SAN such as ``ethe0300186023.sm``.
        """

        if not isinstance(ip_address, str) or not ip_address.strip():
            raise ValueError("ip_address must be a non-empty host name or IP address")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("port must be an integer between 1 and 65535")
        if bool(username) != bool(password):
            raise ValueError("username and password must be provided together")
        if isinstance(timeout, bool) or timeout <= 0:
            raise ValueError("timeout must be greater than zero")

        normalized_scheme = scheme.strip().lower()
        if normalized_scheme not in {"https", "http"}:
            raise ValueError("scheme must be 'https' or 'http'")
        if not isinstance(api_path, str) or not api_path.startswith("/"):
            raise ValueError("api_path must start with '/'")

        self.ip_address = ip_address.strip()
        self.port = port
        self.username = username
        self.password = password
        self.timeout = float(timeout)
        self.verify_ssl = bool(verify_ssl)
        self.scheme = normalized_scheme
        self.protocol = normalized_scheme  # backwards-compatible attribute
        self.api_path = api_path
        if server_hostname is not None:
            server_hostname = server_hostname.strip()
            if not server_hostname:
                raise ValueError("server_hostname must not be empty")
        self._explicit_server_hostname = server_hostname is not None
        self.server_hostname = server_hostname
        self.base_url = f"{self.scheme}://{_host_for_url(self.ip_address)}:{self.port}"

        if self.scheme == "http" and self.verify_ssl:
            logger.warning("Plain HTTP is configured; TLS verification has no effect")

        if cert_file is not None:
            self.cert_file: Path | None = Path(cert_file)
        elif self.scheme == "https":
            filename = f"{_safe_filename_part(self.ip_address)}_public_cert.pem"
            self.cert_file = _default_state_dir() / filename
        else:
            self.cert_file = None

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": f"smgw-theben-conexa/{__version__}",
            }
        )
        self.session.max_redirects = 5
        if username is not None and password is not None:
            self.session.auth = ThebenDigestAuth(username, password)

        self.timings: list[RequestTiming] = []
        self._active_http_roundtrips: list[float] | None = None
        self._mount_tls_adapter()
        if self.scheme == "http":
            adapter = TimingHTTPAdapter()
            adapter.set_http_timing_callback(self._record_http_roundtrip)
            self.session.mount("http://", adapter)
        self._resolved_api_url: str | None = None

        self.user_id: str | None = None
        self.is_connected = False
        self.gateway_info: SmgwInfo | None = None
        self._session_prepared = False

        logger.info("ConexaClient initialised for %s", self.base_url)

    def _mount_tls_adapter(self) -> None:
        if self.scheme == "https":
            adapter = TLSAdapter(
                build_ssl_context(self.verify_ssl),
                server_hostname=self.server_hostname,
            )
            adapter.set_http_timing_callback(self._record_http_roundtrip)
            self.session.mount("https://", adapter)

    def _record_http_roundtrip(self, elapsed: float) -> None:
        if self._active_http_roundtrips is not None:
            self._active_http_roundtrips.append(elapsed)

    def _infer_server_hostname_from_certificate(self) -> None:
        """Use a unique DNS SAN when connecting by IP and no override is set.

        DNS itself is not used to discover the TLS name: the SAN is part of the
        pinned certificate. With multiple DNS SANs no arbitrary choice is made;
        an explicit ``server_hostname`` is then required.
        """

        if self._explicit_server_hostname:
            return
        inferred: str | None = None
        if (
            self.scheme == "https"
            and self.cert_file is not None
            and self.cert_file.exists()
            and _is_ip_address(self.ip_address)
        ):
            dns_sans = _certificate_dns_sans(self.cert_file)
            if len(dns_sans) == 1:
                inferred = dns_sans[0]
        if inferred != self.server_hostname:
            self.server_hostname = inferred
            self._mount_tls_adapter()
            if inferred is not None:
                logger.info("Using certificate SAN %s for TLS verification", inferred)

    # ------------------------------------------------------------------
    # Connection and certificate handling
    # ------------------------------------------------------------------

    def check_connectivity(self, timeout: float = 3) -> tuple[bool, str]:
        """Check DNS resolution and whether the gateway answers ICMP echo requests."""

        logger.info("Checking reachability of %s", self.ip_address)
        try:
            resolved_ip = socket.gethostbyname(self.ip_address)
        except socket.gaierror as exc:
            message = f"DNS resolution failed: {exc}"
            logger.error(message)
            return False, message

        logger.info("DNS resolution succeeded: %s -> %s", self.ip_address, resolved_ip)
        system = platform.system().lower()
        try:
            if system == "windows":
                command = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), resolved_ip]
            else:
                command = ["ping", "-c", "1", "-W", str(int(timeout)), resolved_ip]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="cp850" if system == "windows" else "utf-8",
                errors="ignore",
                timeout=timeout + 2,
                check=False,
            )
        except Exception as exc:
            message = f"Ping failed: {exc}"
            logger.warning(message)
            return False, message

        output = "\n".join(
            part
            for part in (
                getattr(result, "stdout", None),
                getattr(result, "stderr", None),
            )
            if isinstance(part, str)
        )
        if result.returncode == 0 and _PING_REPLY_TTL.search(output):
            logger.info("Ping succeeded: %s is reachable", resolved_ip)
            return True, ""
        if result.returncode == 0:
            message = "Ping failed (return code 0; no successful echo reply in output)"
            logger.warning(message)
            return False, message
        message = f"Ping failed (return code {result.returncode})"
        logger.warning(message)
        return False, message

    def download_certificate(self, force: bool = False) -> None:
        """Download the gateway certificate without validation (TOFU pin).

        If a pin already exists it is reused. ``force=True`` replaces the pin
        after an explicit trust decision, for example after a gateway exchange.
        """

        if self.scheme != "https" or self.cert_file is None:
            logger.info("Certificate download skipped because HTTP is configured")
            return

        if self.cert_file.exists() and not force:
            logger.info("Using existing pinned certificate %s", self.cert_file)
            return
        if force:
            logger.warning("Replacing pinned gateway certificate %s", self.cert_file)

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        try:
            with (
                socket.create_connection(
                    (self.ip_address, self.port), timeout=self.timeout
                ) as raw_socket,
                context.wrap_socket(
                    raw_socket,
                    server_hostname=self.server_hostname or self.ip_address,
                ) as tls_socket,
            ):
                certificate = tls_socket.getpeercert(binary_form=True)
                if not certificate:
                    raise ConexaNetworkError("Gateway did not present a TLS certificate")
                pem = ssl.DER_cert_to_PEM_cert(certificate)
        except ConexaNetworkError:
            raise
        except (OSError, ssl.SSLError) as exc:
            raise ConexaNetworkError(f"Could not download gateway certificate: {exc}") from exc

        try:
            self.cert_file.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.cert_file.with_name(self.cert_file.name + ".tmp")
            temporary.write_text(pem, encoding="ascii")
            os.replace(temporary, self.cert_file)
        except OSError as exc:
            raise ConexaNetworkError(f"Could not store gateway certificate: {exc}") from exc
        logger.info("Stored pinned gateway certificate in %s", self.cert_file)

    def certificate_fingerprint(self) -> str | None:
        """Return the SHA-256 fingerprint of the pinned certificate, if present."""

        if self.cert_file is None or not self.cert_file.exists():
            return None
        try:
            der = ssl.PEM_cert_to_DER_cert(self.cert_file.read_text(encoding="ascii"))
        except (OSError, ValueError) as exc:
            raise ConexaProtocolError(f"Could not read pinned certificate: {exc}") from exc
        return "sha256:" + hashlib.sha256(der).hexdigest()

    def connect(self, check_ping: bool = True, validate: bool = True) -> bool:
        """Prepare the session and by default verify it with ``smgw-info``.

        Args:
            check_ping: Perform a best-effort ICMP ping first.
            validate: Fetch ``smgw-info`` to verify authentication and API access.
                Set to ``False`` only when a request will happen separately.

        Raises:
            ConexaClientError: The TLS setup or validation request failed.
        """

        if check_ping:
            reachable, error = self.check_connectivity()
            if not reachable:
                logger.warning("Reachability check failed: %s; trying anyway", error)

        if self.scheme == "https":
            self.download_certificate()
            self._infer_server_hostname_from_certificate()
            if self.verify_ssl:
                self.session.verify = str(self.cert_file)
                logger.info("TLS verification enabled with %s", self.cert_file)
            else:
                self.session.verify = False
                logger.warning("TLS verification is disabled")

        self._session_prepared = True
        if validate:
            try:
                self.get_gateway_info()
            except Exception:
                self._session_prepared = False
                self.is_connected = False
                raise

        self.is_connected = True
        self.user_id = ""  # legacy marker: connect() was successful
        logger.info("Connection prepared for %s", self.base_url)
        return True

    # ------------------------------------------------------------------
    # Request transport
    # ------------------------------------------------------------------

    def _post_json(self, method: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Send a JSON request to the M2M endpoint and return the decoded object."""

        if not self._session_prepared:
            raise ConexaAuthenticationError("Not connected; call connect() first")

        started = perf_counter()
        http_roundtrips: list[float] = []
        previous_roundtrips = self._active_http_roundtrips
        self._active_http_roundtrips = http_roundtrips
        status: int | None = None
        try:
            # The first request uses the documented entry point and follows its
            # 307 redirect to a user-specific URL. Reuse that resolved URL for
            # later calls instead of paying for the redirect round trip again.
            url = self._resolved_api_url or f"{self.base_url}{self.api_path}"
            payload: dict[str, Any] = {"method": method}
            if params:
                payload.update(params)

            logger.debug("POST %s method=%s", url, method)
            try:
                response = self.session.post(url, json=payload, timeout=self.timeout)
            except requests.exceptions.SSLError as exc:
                pinned = self.cert_file or "<none>"
                hostname = self.server_hostname or self.ip_address
                raise ConexaNetworkError(
                    "TLS verification failed. Check that the connection address or "
                    f"server_hostname matches the certificate ({hostname}); if the gateway "
                    "certificate changed, verify the new fingerprint before replacing the "
                    f"pinned certificate ({pinned}): {exc}"
                ) from exc
            except requests.exceptions.Timeout as exc:
                raise ConexaNetworkError(
                    f"Timeout after {self.timeout:g} s while calling {method}"
                ) from exc
            except requests.exceptions.RequestException as exc:
                raise ConexaNetworkError(f"Network error while calling {method}: {exc}") from exc

            status = response.status_code
            if status == 200:
                self._resolved_api_url = response.url
            if status == 401:
                excerpt = _response_excerpt(response)
                message = f"Authentication failed (HTTP 401) for {method}"
                if excerpt:
                    message += f": {excerpt}"
                raise ConexaAuthenticationError(message, status_code=401, response_body=excerpt)
            if status != 200:
                excerpt = _response_excerpt(response)
                hint = _STATUS_MESSAGES.get(status, f"Unexpected HTTP status {status}")
                message = f"{hint} (HTTP {status}) for {method}"
                if excerpt:
                    message += f": {excerpt}"
                raise ConexaAPIError(message, status_code=status, response_body=excerpt)

            try:
                data = response.json()
            except ValueError as exc:
                raise ConexaProtocolError(
                    f"Gateway response for {method} is not valid JSON: {exc}"
                ) from exc
            if not isinstance(data, dict):
                raise ConexaProtocolError(f"Gateway response for {method} is not a JSON object")
            return data
        finally:
            total_seconds = perf_counter() - started
            gateway_seconds = sum(http_roundtrips)
            self._active_http_roundtrips = previous_roundtrips
            self.timings.append(
                RequestTiming(
                    method=method,
                    total_seconds=total_seconds,
                    gateway_seconds=gateway_seconds,
                    client_seconds=max(0.0, total_seconds - gateway_seconds),
                    http_roundtrips=len(http_roundtrips),
                    status=status,
                )
            )

    @property
    def timing_summary(self) -> TimingSummary:
        """Aggregate timings of all calls made by this client."""

        return summarize_timings(self.timings)

    def reset_timings(self) -> None:
        """Clear collected request timings without affecting the connection."""

        self.timings.clear()

    # ------------------------------------------------------------------
    # API methods
    # ------------------------------------------------------------------

    def get_gateway_info(self) -> SmgwInfo:
        """Fetch gateway information (``smgw-info``)."""

        logger.info("Fetching gateway information")
        result = _parse_gateway_info(self._post_json("smgw-info"))
        self.gateway_info = result
        return result

    def get_user_info(self) -> list[UsagePoint]:
        """Fetch all tariff usage points (``user-info``)."""

        logger.info("Fetching tariff usage points")
        return _parse_usage_points(self._post_json("user-info"))

    def get_active_usage_points(self) -> list[UsagePoint]:
        """Fetch usage points and select running tariffs, preferring TAF 7."""

        return select_active_usage_points(self.get_user_info())

    def get_preferred_usage_points(self) -> list[UsagePoint]:
        """Fetch one preferred reading view per meter (TAF 7 first).

        Use this when reading values for consumption reporting; unlike
        :meth:`get_active_usage_points`, it avoids duplicate readings when a
        meter exposes both TAF 1 and TAF 7.
        """

        return select_preferred_usage_points(self.get_user_info())

    def get_meter_ids(self) -> list[str]:
        """Fetch the distinct meter IDs referenced by the gateway's usage points."""

        return list(group_usage_points_by_meter(self.get_user_info()))

    def get_usage_point_info(
        self,
        usage_point_id: str,
        database: DatabaseType | str | None = None,
    ) -> UsagePointInfo:
        """Fetch details and channel definitions of one usage point."""

        logger.info("Fetching details for usage point %s", usage_point_id)
        params: dict[str, Any] = {"usage-point-id": usage_point_id}
        if database is not None:
            params["database"] = _coerce_database(database).value
        return _parse_usage_point_info(self._post_json("usage-point-info", params))

    def get_log(
        self,
        fromtime: str | datetime | None = None,
        totime: str | datetime | None = None,
        fromindex: int | None = None,
        count: int | None = None,
    ) -> list[LogEntry]:
        """Fetch logbook entries (``log``).

        Only the parameter combinations permitted by IF_GW_CON A-2.5 are accepted.
        ``count`` is capped at the protocol maximum of 1500 entries.
        """

        params = _build_log_parameters(fromtime, totime, fromindex, count)
        logger.info("Fetching logbook entries")
        return _parse_log_entries(self._post_json("log", params))

    def get_readings(
        self,
        usage_point_id: str,
        database: DatabaseType | str,
        channels: Sequence[str] | None = None,
        last_reading: bool = False,
        fromtime: str | datetime | None = None,
        totime: str | datetime | None = None,
    ) -> list[ChannelReadings]:
        """Fetch measurements (``readings``).

        If ``last_reading`` is false, both times are required. If both are omitted,
        the last 24 hours are requested. The protocol maximum of 31 days per request is
        enforced locally.
        """

        params = _build_readings_parameters(
            usage_point_id,
            database,
            channels,
            last_reading,
            fromtime,
            totime,
        )
        logger.info("Fetching readings for usage point %s", usage_point_id)
        return _parse_channel_readings(self._post_json("readings", params))

    def trigger_self_test(self) -> bool:
        """Trigger the gateway self-test (``self-test``)."""

        logger.info("Triggering gateway self-test")
        try:
            self._post_json("self-test")
        except ConexaAPIError as exc:
            if exc.status_code == 403:
                logger.warning(
                    "Self-test refused: it may only run once every 10 minutes or already be running"
                )
            raise
        logger.info("Self-test triggered successfully")
        return True

    # ------------------------------------------------------------------
    # Lifecycle helpers
    # ------------------------------------------------------------------

    def close(self) -> None:
        """Close the underlying HTTP session."""

        if self.session is not None:
            self.session.close()
            logger.info("Client session closed")
        self._session_prepared = False
        self._resolved_api_url = None
        self.is_connected = False
        self.user_id = None

    def __enter__(self) -> ConexaClient:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def __repr__(self) -> str:
        return (
            f"ConexaClient(host={self.ip_address!r}, port={self.port}, "
            f"scheme={self.scheme!r}, connected={self.is_connected})"
        )


def _coerce_database(database: DatabaseType | str) -> DatabaseType:
    if isinstance(database, DatabaseType):
        return database
    try:
        return DatabaseType(database)
    except ValueError as exc:
        allowed = ", ".join(item.value for item in DatabaseType)
        raise ValueError(f"Unknown database {database!r}; allowed values: {allowed}") from exc


def _load_env_file(load_env_file: bool) -> None:
    if not load_env_file:
        return
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dependency is declared
        logger.debug("python-dotenv is not installed; using process environment only")
    else:
        # Load the .env of the caller's working directory, not one that happens
        # to sit next to this library file. Existing process variables win.
        load_dotenv(dotenv_path=Path.cwd() / ".env")


def _client_kwargs_from_env(suffix: str = "") -> dict[str, Any]:
    ip_address = os.getenv("CONEXA_IP_ADDRESS")
    if not ip_address:
        raise ValueError("Environment variable CONEXA_IP_ADDRESS is not set")

    port_raw = os.getenv("CONEXA_PORT", str(DEFAULT_PORT))
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ValueError(f"CONEXA_PORT is not an integer: {port_raw!r}") from exc

    timeout_raw = os.getenv("CONEXA_TIMEOUT", str(DEFAULT_TIMEOUT))
    try:
        timeout = float(timeout_raw)
    except ValueError as exc:
        raise ValueError(f"CONEXA_TIMEOUT is not a number: {timeout_raw!r}") from exc

    cert_file = os.getenv("CONEXA_CERT_FILE") or None
    return {
        "ip_address": ip_address,
        "port": port,
        "username": os.getenv(f"CONEXA_USERNAME{suffix}"),
        "password": os.getenv(f"CONEXA_PASSWORD{suffix}"),
        "cert_file": cert_file,
        "verify_ssl": _env_bool("CONEXA_VERIFY_SSL", True),
        "timeout": timeout,
        "scheme": os.getenv("CONEXA_SCHEME", "https"),
        "api_path": os.getenv("CONEXA_API_PATH", DEFAULT_API_PATH),
        "server_hostname": os.getenv("CONEXA_SERVER_HOSTNAME") or None,
    }


def _client_from_env(suffix: str = "") -> ConexaClient:
    return create_client(**_client_kwargs_from_env(suffix))


def create_client(
    ip_address: str,
    port: int = DEFAULT_PORT,
    username: str | None = None,
    password: str | None = None,
    cert_file: str | os.PathLike[str] | None = None,
    verify_ssl: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
    *,
    scheme: str = "https",
    api_path: str = DEFAULT_API_PATH,
    server_hostname: str | None = None,
) -> ConexaClient:
    """Create a client from explicit connection settings.

    This factory does not read ``.env`` or process environment variables. All
    connection settings can be passed directly by an application. Use
    :func:`create_clients` for several credential sets of the same gateway.
    """

    return ConexaClient(
        ip_address=ip_address,
        port=port,
        username=username,
        password=password,
        cert_file=cert_file,
        verify_ssl=verify_ssl,
        timeout=timeout,
        scheme=scheme,
        api_path=api_path,
        server_hostname=server_hostname,
    )


def create_clients(
    ip_address: str,
    credentials: Iterable[tuple[str | None, str | None]] | None = None,
    *,
    port: int = DEFAULT_PORT,
    cert_file: str | os.PathLike[str] | None = None,
    verify_ssl: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
    scheme: str = "https",
    api_path: str = DEFAULT_API_PATH,
    server_hostname: str | None = None,
) -> list[ConexaClient]:
    """Create one client per explicit ``(username, password)`` pair.

    All clients share the gateway connection settings. With no credentials, a
    single unauthenticated client is returned – matching
    :func:`create_clients_from_env`.
    """

    credential_list = list(credentials or ())
    if not credential_list:
        credential_list = [(None, None)]
    return [
        create_client(
            ip_address,
            port=port,
            username=username,
            password=password,
            cert_file=cert_file,
            verify_ssl=verify_ssl,
            timeout=timeout,
            scheme=scheme,
            api_path=api_path,
            server_hostname=server_hostname,
        )
        for username, password in credential_list
    ]


def _numbered_credential_indices() -> list[int]:
    indices: set[int] = set()
    pattern = re.compile(r"^CONEXA_(?:USERNAME|PASSWORD)(\d+)$")
    for key in os.environ:
        match = pattern.match(key)
        if match:
            indices.add(int(match.group(1)))
    return sorted(indices)


def create_clients_from_env(*, load_env_file: bool = True) -> list[ConexaClient]:
    """Create one client for every configured credential set.

    Numbered pairs like ``CONEXA_USERNAME1``/``CONEXA_PASSWORD1`` and
    ``CONEXA_USERNAME2``/``CONEXA_PASSWORD2`` are supported alongside the
    classic unnumbered pair. All clients share the gateway settings
    ``CONEXA_IP_ADDRESS``, ``CONEXA_PORT``, ``CONEXA_SCHEME``,
    ``CONEXA_SERVER_HOSTNAME``, ``CONEXA_API_PATH``, ``CONEXA_CERT_FILE``,
    ``CONEXA_VERIFY_SSL`` and ``CONEXA_TIMEOUT``.
    """

    _load_env_file(load_env_file)
    clients: list[ConexaClient] = []
    classic_configured = any(
        os.getenv(name) is not None for name in ("CONEXA_USERNAME", "CONEXA_PASSWORD")
    )
    if classic_configured:
        clients.append(_client_from_env())
    for index in _numbered_credential_indices():
        clients.append(_client_from_env(str(index)))
    if not clients:
        clients.append(_client_from_env())
    return clients


def create_client_from_env(
    *, load_env_file: bool = True, credential_index: int | None = None
) -> ConexaClient:
    """Create a client from ``CONEXA_*`` environment variables.

    With ``load_env_file=True`` (default), a ``.env`` file is loaded first using
    python-dotenv. Supported variables include ``CONEXA_IP_ADDRESS``,
    ``CONEXA_PORT``, ``CONEXA_USERNAME``, ``CONEXA_PASSWORD``,
    ``CONEXA_SERVER_HOSTNAME``, ``CONEXA_SCHEME``, ``CONEXA_API_PATH``,
    ``CONEXA_CERT_FILE``, ``CONEXA_VERIFY_SSL`` and ``CONEXA_TIMEOUT``.

    Multiple credentials can be configured as ``CONEXA_USERNAME1`` /
    ``CONEXA_PASSWORD1``, ``CONEXA_USERNAME2`` / ``CONEXA_PASSWORD2``, ...
    Use :func:`create_clients_from_env` for all pairs, or pass
    ``credential_index=1`` to select one numbered pair explicitly.
    """

    _load_env_file(load_env_file)
    if credential_index is not None:
        if credential_index < 0:
            raise ValueError("credential_index must not be negative")
        suffix = str(credential_index)
        if not any(
            os.getenv(f"CONEXA_{prefix}{suffix}") is not None for prefix in ("USERNAME", "PASSWORD")
        ):
            raise ValueError(f"No numbered CONEXA credentials found for index {credential_index}")
        return _client_from_env(suffix)

    if any(os.getenv(name) is not None for name in ("CONEXA_USERNAME", "CONEXA_PASSWORD")):
        return _client_from_env()

    indices = _numbered_credential_indices()
    if len(indices) > 1:
        joined = ", ".join(str(index) for index in indices)
        raise ValueError(
            "Multiple numbered CONEXA credential pairs are configured "
            f"({joined}); use create_clients_from_env() or credential_index=..."
        )
    if len(indices) == 1:
        return _client_from_env(str(indices[0]))
    return _client_from_env()


__all__ = [
    "ConexaClient",
    "create_client",
    "create_client_from_env",
    "create_clients",
    "create_clients_from_env",
]
