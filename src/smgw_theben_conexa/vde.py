"""Convert CONEXA JSON models into VDE-AR-E-2418-6 objects and XML.

The conversion follows the data mapping of TRuDI's Theben JSON adapter. It is
an export of the available readings and log entries, not a reimplementation of
TRuDI's TAF evaluation or tariff calculation.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Any

from obis_parser import OBIS, DLMSUnit

try:
    from xsdata.formats.dataclass.serializers import XmlSerializer
    from xsdata.formats.dataclass.serializers.config import SerializerConfig
    from xsdata.models.datatype import XmlDateTime

    from .vde2418 import ar_2418_6 as vde
    from .vde2418.espi_derived import ServiceCategory
except ModuleNotFoundError as exc:  # pragma: no cover - depends on optional extra
    raise ImportError(
        "Für den VDE-Export wird das optionale Paket 'xsdata' benötigt. "
        "Installation: pip install 'smgw-theben-conexa[vde]'"
    ) from exc

from ._version import __version__
from .client import MAX_READING_RANGE
from .history import collect_readings
from .models import (
    Channel,
    ChannelReadings,
    DatabaseType,
    LogEntry,
    Reading,
    SmgwInfo,
    UsagePointInfo,
)
from .models import UsagePoint as GatewayUsagePoint

_VDE_UOM_BY_UNIT: MappingProxyType[DLMSUnit, int] = MappingProxyType(
    {
        DLMSUnit.DEGREE: 9,
        DLMSUnit.JOULE: 31,
        DLMSUnit.WATT: 38,
        DLMSUnit.VOLT_AMPERE: 61,
        DLMSUnit.VAR: 63,
        DLMSUnit.WATT_HOUR: 72,
        DLMSUnit.VOLT_AMPERE_HOUR: 71,
        DLMSUnit.VAR_HOUR: 73,
        DLMSUnit.AMPERE: 5,
        DLMSUnit.VOLT: 29,
        DLMSUnit.HERTZ: 33,
    }
)


def _hex_bytes(value: object) -> bytes | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return bytes.fromhex(text)
    except ValueError:
        return None


def _required_hex_bytes(value: object, field: str) -> bytes:
    raw = _hex_bytes(value)
    if raw is None:
        raise ValueError(f"{field} is not valid hexadecimal data")
    return raw


def _integer(value: object, field: str) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an integer, got {value!r}") from exc


def _xml_datetime(value: str, field: str) -> XmlDateTime:
    try:
        return XmlDateTime.from_string(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} is not a valid ISO-8601 timestamp: {value!r}") from exc


def _timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field} is not a valid ISO-8601 timestamp: {value!r}") from exc
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _obis_hex(value: str) -> str:
    obis = OBIS.parse(value)
    if obis is None:
        msg = f"Invalid OBIS code in reading: {value!r}"
        raise ValueError(msg)
    f_value = 255 if obis.f is None else obis.f
    return bytes((int(obis.a), obis.b, obis.c, obis.d, obis.e, f_value)).hex()


def _service_kind(obis_hex: str | None) -> int:
    """Map OBIS group A to an ESPI ServiceKind value like the TRuDI adapter."""

    if obis_hex is None:
        return 0
    obis = OBIS.parse(obis_hex)
    if obis is None:
        return 0
    return {1: 0, 5: 5, 7: 1, 6: 4, 8: 2}.get(obis.a, 0)


def _vde_uom(channel: Channel) -> int:
    if not channel.unit:
        return 72  # TRuDI default for a channel without a unit
    unit = DLMSUnit.from_raw(channel.unit)
    if unit is None:
        return 0
    return _VDE_UOM_BY_UNIT.get(unit, 0)


def _measurement_period(obis_hex: str) -> int:
    obis = OBIS.parse(obis_hex)
    if obis is None:
        return 900
    return 3600 if obis.a == 7 else 900


def _status_fields(cosem_status: str) -> tuple[str | None, int]:
    """Derive statusFNN/statusPTB from the eight-byte combined status word.

    This mirrors the small bit-order conversion used by the Theben TRuDI
    adapter. Invalid or unexpected status values are passed through as
    ``statusFNN`` without claiming a PTB status.
    """

    raw = cosem_status.strip()
    try:
        data = bytearray(bytes.fromhex(raw))
    except ValueError:
        return (raw or None, 0)
    if len(data) != 8:
        return (raw or None, 0)

    smgw = data[:4]
    if smgw[-1] in (5, 7):
        smgw.reverse()
    else:
        for index, byte in enumerate(smgw):
            smgw[index] = int(f"{byte:08b}"[::-1], 2)
    if smgw[0] not in (5, 7):
        return (raw or None, 0)

    def bit(number: int) -> bool:
        return bool(smgw[number // 8] & (1 << (number % 8)))

    ptb = 0
    if bit(12):
        ptb = 1
    if bit(13):
        ptb = 2
    if bit(14):
        ptb = 3
    if bit(8):
        ptb = 4
    return (None if bit(1) else raw or None, ptb)


def _firmware(info: SmgwInfo) -> list[Any]:
    firmware = info.firmware_info
    if not (firmware.component or firmware.version or firmware.hash):
        return []
    return [
        vde.FirmwareComponent(
            name=firmware.component or "Firmware",
            version=firmware.version or None,
            checksum=firmware.hash or None,
        )
    ]


def _certificates(info: SmgwInfo) -> list[Any]:
    """Build VDE certificates with the same ids/types as the TRuDI adapter."""

    certificates: list[Any] = []
    raw = info.certificates or {}
    next_id = 1
    han = raw.get("han") if isinstance(raw, dict) else None
    if isinstance(han, dict):
        content = _hex_bytes(han.get("tls"))
        if content:
            certificates.append(vde.Certificate(cert_id=next_id, cert_type=3, cert_content=content))
            next_id += 1

    wan = raw.get("wan") if isinstance(raw, dict) else None
    if isinstance(wan, list):
        for entry in wan:
            if not isinstance(entry, dict):
                continue
            for key, cert_type in (("sig", 1), ("sub-ca", 2)):
                content = _hex_bytes(entry.get(key))
                if content:
                    certificates.append(
                        vde.Certificate(cert_id=next_id, cert_type=cert_type, cert_content=content)
                    )
                    next_id += 1
    return certificates


def _smgw(info: SmgwInfo, certificates: Sequence[Any]) -> Any:
    return vde.Smgw(
        smgw_id=info.smgw_id,
        firmware_version=info.firmware_info.version or None,
        firmware_component=_firmware(info),
        cert_id=[certificate.cert_id for certificate in certificates],
    )


def _meter_for_channel(usage_point: GatewayUsagePoint, raw_obis: str, meter_id: str | None) -> str:
    if meter_id:
        return meter_id
    meter_ids = [item.meter_id for item in usage_point.meter if item.meter_id]
    if len(meter_ids) == 1:
        return meter_ids[0]
    lowered = raw_obis.lower()
    matches = [candidate for candidate in meter_ids if candidate.lower() in lowered]
    if len(matches) == 1:
        return matches[0]
    raise ValueError("Cannot assign a reading channel to a unique meter; pass meter_id explicitly")


def _qualified_logical_name(
    *,
    raw_obis: str,
    obis_hex: str,
    meter_id: str,
    database: DatabaseType,
    usage_point_id: str,
) -> str:
    if database is DatabaseType.ORIGIN:
        return f"{obis_hex}.{meter_id}.sm"
    if "." in raw_obis:
        return raw_obis
    suffix = usage_point_id.split(".", 1)[1] if "." in usage_point_id else usage_point_id
    return f"{obis_hex}.{suffix}"


def _reading_interval(
    readings: Sequence[Reading],
    *,
    measurement_period: int,
) -> tuple[Any, list[Any]]:
    ordered = sorted(
        readings,
        key=lambda item: (
            _timestamp(item.capture_time, "reading.capture_time"),
            _timestamp(item.target_time or item.capture_time, "reading.target_time"),
        ),
    )
    first = ordered[0]
    last = ordered[-1]
    start = _timestamp(first.capture_time, "reading.capture_time")
    end = _timestamp(last.capture_time, "reading.capture_time")
    block = vde.IntervalBlockExtension(
        interval=vde.DateTimeInterval(
            start=_xml_datetime(first.capture_time, "reading.capture_time"),
            duration=max(0, int((end - start).total_seconds())),
        )
    )
    for reading in ordered:
        status_fnn, status_ptb = _status_fields(reading.cosem_status)
        values: dict[str, Any] = {
            "value": _integer(reading.value, "reading.value"),
            "target_time": _xml_datetime(
                reading.target_time or reading.capture_time, "reading.target_time"
            ),
            "time_period": vde.DateTimeInterval(
                start=_xml_datetime(reading.capture_time, "reading.capture_time"),
                duration=measurement_period,
            ),
            "status_ptb": status_ptb,
        }
        if status_fnn is not None:
            values["status_fnn"] = status_fnn
        if reading.signature:
            values["signature"] = _required_hex_bytes(reading.signature, "reading.signature")
        block.interval_reading.append(vde.IntervalReadingExtension(**values))
    return block


def _log_entry(log: LogEntry) -> Any:
    event_level = _integer(log.level, "log.level")
    if event_level not in (1, 2, 3, 4):
        event_level = 5  # EXTENSION
    return vde.LogEntry(
        record_number=_integer(log.index, "log.index"),
        log_event=[
            vde.LogEvent(
                level=event_level,
                text=log.message or None,
                outcome=_integer(log.outcome, "log.outcome"),
                timestamp=_xml_datetime(log.time, "log.time"),
                subject_identity=log.subject_identity or None,
                user_identity=log.user_identity or None,
                type_value=vde.Evis(
                    vendor_id=log.vendor_id or None,
                    event_id=_integer(log.event_id, "log.event_id"),
                    event_sub_id=_integer(log.event_sub_id, "log.event_sub_id"),
                ),
            )
        ],
    )


def build_vde_usage_points(
    *,
    smgw_info: SmgwInfo,
    usage_point: GatewayUsagePoint,
    usage_point_info: UsagePointInfo,
    readings: Sequence[ChannelReadings],
    logs: Iterable[LogEntry] = (),
    database: DatabaseType | str = DatabaseType.ORIGIN,
    customer_id: str | None = None,
    meter_id: str | None = None,
    generator_version: str | None = None,
) -> Any:
    """Build a VDE-AR-E-2418-6 ``UsagePoints`` object from gateway models.

    The object can be rendered with :func:`render_vde_xml`.
    """

    database_type = DatabaseType(database) if not isinstance(database, DatabaseType) else database
    origin_channels = usage_point_info.channels(DatabaseType.ORIGIN)
    metadata_channels = usage_point_info.channels(database_type) or origin_channels
    by_obis: dict[str, Channel] = {}
    for channel in metadata_channels:
        try:
            by_obis[_obis_hex(channel.obis)] = channel
        except ValueError:
            continue

    grouped: dict[tuple[str, str], tuple[Channel, list[Reading]]] = {}
    for channel_readings in readings:
        if not channel_readings.readings:
            continue
        obis_hex = _obis_hex(channel_readings.obis)
        channel = by_obis.get(obis_hex)
        if channel is None:
            raise ValueError(f"No channel metadata for OBIS code {channel_readings.obis!r}")
        channel_meter = _meter_for_channel(usage_point, channel_readings.obis, meter_id)
        key = (channel_meter, obis_hex)
        if key in grouped:
            grouped[key][1].extend(channel_readings.readings)
        else:
            grouped[key] = (channel, list(channel_readings.readings))

    service_obis = None
    if origin_channels:
        with suppress(ValueError):
            service_obis = _obis_hex(origin_channels[0].obis)
    certificates = _certificates(smgw_info)
    smgw = _smgw(smgw_info, certificates)
    invoicing_id = (
        usage_point_info.emts[0] if usage_point_info.emts else ""
    ) or usage_point.delivery_id
    usage_point_id = usage_point_info.usage_point_id or usage_point.usage_point_id
    resolved_customer_id = customer_id or usage_point_id

    meters: list[Any] = []
    for (channel_meter, obis_hex), (channel, values) in grouped.items():
        scaler = _integer(channel.scaler, "channel.scaler")
        uom = _vde_uom(channel)
        period = _measurement_period(obis_hex)
        obis = OBIS.parse(obis_hex)
        description = obis.name if obis is not None else None
        interval = _reading_interval(values, measurement_period=period)
        reading_type = vde.ReadingTypeExtension(
            power_of_ten_multiplier=0,
            uom=uom,
            scaler=scaler,
            obis_code=obis_hex,
            qualified_logical_name=_qualified_logical_name(
                raw_obis=channel.obis,
                obis_hex=obis_hex,
                meter_id=channel_meter,
                database=database_type,
                usage_point_id=usage_point_id,
            ),
            description=description,
            measurement_period=period,
        )
        meters.append(
            vde.MeterReadingExtension(
                meter=vde.MeterType(meter_id=channel_meter),
                meter_reading_id=usage_point.metering_point_id or usage_point_id,
                reading_type=reading_type,
                interval_block=[interval],
            )
        )

    vendor_config = None
    taf_profile = _hex_bytes(usage_point_info.taf_profile)
    if taf_profile:
        vendor_config = vde.VendorConfig(taf_profile=taf_profile)

    usage_point_obj = vde.UsagePointExtension(
        service_category=ServiceCategory(kind=_service_kind(service_obis)),
        usage_point_id=usage_point_id,
        customer=vde.Customer(customer_id=resolved_customer_id),
        invoicing_party=vde.InvoicingParty(invoicing_party_id=invoicing_id)
        if invoicing_id
        else None,
        smgw=smgw,
        vendor_config=vendor_config,
        certificate=certificates,
        tariff_name=usage_point_info.usage_point_name or usage_point.usage_point_name or None,
        log_entry=[_log_entry(entry) for entry in logs],
        meter_reading=meters,
    )
    return vde.UsagePoints(
        generator_version=generator_version or f"smgw-theben-conexa {__version__}",
        usage_point=[usage_point_obj],
    )


def render_vde_xml(document: Any, *, pretty: bool = True) -> str:
    """Serialize a ``UsagePoints`` object as VDE-AR-E-2418-6 XML."""

    serializer = XmlSerializer(
        config=SerializerConfig(
            indent="  " if pretty else None,
            xml_declaration=True,
            encoding="UTF-8",
        )
    )
    return serializer.render(
        document,
        ns_map={
            None: "http://vde.de/AR_2418-6.xsd",
            "espi": "http://naesb.org/espi",
        },
    )


def to_vde_xml(
    *,
    smgw_info: SmgwInfo,
    usage_point: GatewayUsagePoint,
    usage_point_info: UsagePointInfo,
    readings: Sequence[ChannelReadings],
    logs: Iterable[LogEntry] = (),
    database: DatabaseType | str = DatabaseType.ORIGIN,
    customer_id: str | None = None,
    meter_id: str | None = None,
    generator_version: str | None = None,
    pretty: bool = True,
) -> str:
    """Convenience helper: build the VDE object model and serialize it as XML."""

    document = build_vde_usage_points(
        smgw_info=smgw_info,
        usage_point=usage_point,
        usage_point_info=usage_point_info,
        readings=readings,
        logs=logs,
        database=database,
        customer_id=customer_id,
        meter_id=meter_id,
        generator_version=generator_version,
    )
    return render_vde_xml(document, pretty=pretty)


def _resolve_usage_point(
    client: Any,
    usage_point: GatewayUsagePoint | str | None,
) -> GatewayUsagePoint:
    if isinstance(usage_point, GatewayUsagePoint):
        return usage_point
    if isinstance(usage_point, str):
        for candidate in client.get_user_info():
            if candidate.usage_point_id == usage_point:
                return candidate
        raise ValueError(f"Usage point {usage_point!r} was not found in user-info")
    points = client.get_preferred_usage_points()
    if len(points) == 1:
        return points[0]
    if not points:
        raise ValueError("No running usage point is available")
    raise ValueError("Multiple preferred usage points are available; pass usage_point explicitly")


def fetch_vde_usage_points(
    client: Any,
    usage_point: GatewayUsagePoint | str | None = None,
    *,
    database: DatabaseType | str = DatabaseType.ORIGIN,
    fromtime: str | datetime | None = None,
    totime: str | datetime | None = None,
    channels: Sequence[str] | None = None,
    include_logs: bool = True,
    log_count: int = 100,
    window: timedelta = MAX_READING_RANGE,
    pause_seconds: float = 0.5,
    customer_id: str | None = None,
    meter_id: str | None = None,
    generator_version: str | None = None,
) -> Any:
    """Fetch all required responses from a connected client and build a VDE document.

    Without ``fromtime``/``totime`` the latest value of each channel is read
    (``last-reading: true``). When both times are supplied, history is fetched
    sequentially in windows of at most 31 days. The two time arguments always
    belong together. A single usage point can be passed as object or ID; if it
    is omitted, exactly one preferred usage point must be available.
    """

    if (fromtime is None) != (totime is None):
        raise ValueError("fromtime and totime must be supplied together")
    database_type = database if isinstance(database, DatabaseType) else DatabaseType(database)
    point = _resolve_usage_point(client, usage_point)
    details = client.get_usage_point_info(point.usage_point_id, database_type)

    if fromtime is None:
        readings = client.get_readings(
            point.usage_point_id,
            database_type,
            channels=channels,
            last_reading=True,
        )
    else:
        readings = collect_readings(
            client,
            point.usage_point_id,
            database_type,
            channels,
            fromtime=fromtime,
            totime=totime,
            window=window,
            pause_seconds=pause_seconds,
        )

    logs = []
    if include_logs:
        if fromtime is None:
            logs = client.get_log(count=log_count)
        else:
            logs = client.get_log(fromtime=fromtime, totime=totime, count=log_count)

    return build_vde_usage_points(
        smgw_info=client.get_gateway_info(),
        usage_point=point,
        usage_point_info=details,
        readings=readings,
        logs=logs,
        database=database_type,
        customer_id=customer_id,
        meter_id=meter_id,
        generator_version=generator_version,
    )


def fetch_vde_xml(
    client: Any,
    usage_point: GatewayUsagePoint | str | None = None,
    *,
    database: DatabaseType | str = DatabaseType.ORIGIN,
    fromtime: str | datetime | None = None,
    totime: str | datetime | None = None,
    channels: Sequence[str] | None = None,
    include_logs: bool = True,
    log_count: int = 100,
    window: timedelta = MAX_READING_RANGE,
    pause_seconds: float = 0.5,
    customer_id: str | None = None,
    meter_id: str | None = None,
    generator_version: str | None = None,
    pretty: bool = True,
) -> str:
    """Fetch gateway data and return the VDE-AR-E-2418-6 XML string."""

    document = fetch_vde_usage_points(
        client,
        usage_point,
        database=database,
        fromtime=fromtime,
        totime=totime,
        channels=channels,
        include_logs=include_logs,
        log_count=log_count,
        window=window,
        pause_seconds=pause_seconds,
        customer_id=customer_id,
        meter_id=meter_id,
        generator_version=generator_version,
    )
    return render_vde_xml(document, pretty=pretty)


__all__ = [
    "build_vde_usage_points",
    "fetch_vde_usage_points",
    "fetch_vde_xml",
    "render_vde_xml",
    "to_vde_xml",
]
