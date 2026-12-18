"""Tests for the JSON-to-VDE-AR-E-2418-6 exporter."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
import xmlschema

from smgw_theben_conexa import (
    build_vde_usage_points,
    render_vde_xml,
    to_vde_xml,
)
from smgw_theben_conexa.client import (
    _parse_channel_readings,
    _parse_gateway_info,
    _parse_log_entries,
    _parse_usage_point_info,
    _parse_usage_points,
)
from smgw_theben_conexa.models import DatabaseType
from smgw_theben_conexa.vde import _status_fields
from tests.factories import (
    log_payload,
    reading,
    readings_payload,
    smgw_info_payload,
    usage_point,
    usage_point_info_payload,
    user_info_payload,
)

VDE_NS = "http://vde.de/AR_2418-6.xsd"
ESPI_NS = "http://naesb.org/espi"
SCHEMA = xmlschema.XMLSchema(str(Path(__file__).parent / "schemas" / "vde2418" / "AR_2418-6.xsd"))


def _models(
    *,
    channels: list[dict[str, str]] | None = None,
    reading_entries: list[dict[str, Any]] | None = None,
    logs: bool = False,
):
    info = _parse_gateway_info(smgw_info_payload())
    point = _parse_usage_points(
        user_info_payload(
            [usage_point(usage_point_id="TEST.taf7.sm", taf_number="7", meter_id="TESTMETER0001")]
        )
    )[0]
    details_payload = (
        usage_point_info_payload(
            usage_point_id="TEST.taf7.sm",
            name="Haushalt TAF 7",
            databases=[{"database": "origin", "channels": channels}],
        )
        if channels is not None
        else usage_point_info_payload(usage_point_id="TEST.taf7.sm", name="Haushalt TAF 7")
    )
    details = _parse_usage_point_info(details_payload)
    if reading_entries is None:
        reading_entries = [{"obis": "0100010800ff", "readings": [reading(value="1234567")]}]
    readings = _parse_channel_readings(readings_payload(reading_entries))
    log_entries = _parse_log_entries(log_payload()) if logs else []
    return info, point, details, readings, log_entries


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if _local(child) == name]


def _descendants(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element.iter() if _local(child) == name]


def _text(element: ET.Element, name: str) -> str:
    matches = _descendants(element, name)
    assert matches, f"no {name} below {_local(element)}"
    return matches[0].text or ""


def _build_xml(**kwargs: Any) -> str:
    info, point, details, readings, logs = _models(**kwargs)
    return to_vde_xml(
        smgw_info=info,
        usage_point=point,
        usage_point_info=details,
        readings=readings,
        logs=logs,
    )


def test_vde_xml_is_valid_against_the_published_schema() -> None:
    xml = _build_xml()

    errors = list(SCHEMA.iter_errors(xml))
    assert not errors, [error.reason for error in errors[:3]]
    root = ET.fromstring(xml)
    assert root.tag == f"{{{VDE_NS}}}UsagePoints"
    assert _text(root, "usagePointId") == "TEST.taf7.sm"
    assert _text(root, "tariffName") == "Haushalt TAF 7"
    assert _text(root, "customerId") == "TEST.taf7.sm"
    assert _text(root, "invoicingPartyId") == "emt-test.sm"
    assert _text(root, "smgwId") == "ETHE-TEST-0001"
    assert _text(root, "FirmwareVersion") == "v3.87.0-cc"
    assert _text(root, "GeneratorVersion").startswith("smgw-theben-conexa ")
    assert _text(root, "tafProfile") == "3082116B06092A8648"


def test_vde_conversion_maps_reading_type_units_scaler_and_interval() -> None:
    xml = _build_xml()
    root = ET.fromstring(xml)

    assert _text(root, "powerOfTenMultiplier") == "0"
    assert _text(root, "uom") == "72"
    assert _text(root, "scaler") == "-1"
    assert _text(root, "obisCode") == "0100010800ff"
    assert _text(root, "qualifiedLogicalName") == "0100010800ff.TESTMETER0001.sm"
    assert _text(root, "measurementPeriod") == "900"
    assert _text(root, "meterId") == "TESTMETER0001"
    assert _text(root, "meterReadingId") == "DE0000000000000000000000000TEST"

    interval = _descendants(root, "IntervalReading")[0]
    assert _text(interval, "value") == "1234567"
    assert _text(interval, "targetTime") == "2026-01-15T10:30:00Z"
    assert _text(interval, "start") == "2026-01-15T10:29:57Z"
    assert _descendants(interval, "duration")[0].text == "900"
    assert _text(interval, "statusPTB") == "3"

    block = _descendants(root, "IntervalBlock")[0]
    block_interval = _children(block, "interval")[0]
    assert _text(block_interval, "start") == "2026-01-15T10:29:57Z"
    assert _text(block_interval, "duration") == "0"


def test_vde_conversion_preserves_all_readings_in_sorted_interval_block() -> None:
    xml = _build_xml(
        reading_entries=[
            {
                "obis": "0100010800ff",
                "readings": [
                    reading(
                        value="200",
                        capture_time="2026-01-15T10:14:57Z",
                        target_time="2026-01-15T10:15:00Z",
                    ),
                    reading(
                        value="100",
                        capture_time="2026-01-15T09:59:57Z",
                        target_time="2026-01-15T10:00:00Z",
                    ),
                ],
            }
        ]
    )
    root = ET.fromstring(xml)
    assert not list(SCHEMA.iter_errors(xml))

    interval_values = [item.text for item in _descendants(root, "value")]
    assert interval_values == ["100", "200"]
    block = _descendants(root, "IntervalBlock")[0]
    block_interval = _children(block, "interval")[0]
    assert _text(block_interval, "start") == "2026-01-15T09:59:57Z"
    assert _text(block_interval, "duration") == "900"
    assert len(_descendants(root, "timePeriod")) == 2
    assert len(_descendants(root, "targetTime")) == 2


def test_vde_conversion_maps_log_entries_and_certificates() -> None:
    xml = _build_xml(logs=True)
    root = ET.fromstring(xml)
    assert not list(SCHEMA.iter_errors(xml))

    assert _text(root, "recordNumber") == "100"
    assert _text(root, "level") == "1"
    assert _text(root, "text") == "Beispiel-Logeintrag"
    assert _text(root, "timestamp") == "2026-01-15T10:00:00Z"
    assert _text(root, "outcome") == "0"
    assert _text(root, "eventId") == "16001"
    assert _text(root, "eventSubId") == "0"
    assert _text(root, "vendorId") == "BSI"
    assert _text(root, "subjectIdentity") == "TEST.taf1.sm"

    cert_types = [item.text for item in _descendants(root, "certType")]
    assert cert_types == ["3", "1", "2"]
    cert_ids = [item.text for item in _descendants(root, "certId")]
    assert cert_ids == ["1", "2", "3", "1", "2", "3"]


@pytest.mark.parametrize(
    ("unit_code", "obis", "expected_uom", "expected_period"),
    [
        ("27", "0100100700ff", "38", "900"),
        ("30", "0100010800ff", "72", "900"),
        ("32", "0100030800ff", "73", "900"),
        ("35", "0100200700ff", "29", "900"),
        ("44", "01000e0700ff", "33", "900"),
        ("30", "0700010800ff", "72", "3600"),
    ],
)
def test_vde_conversion_maps_units_and_measurement_period(
    unit_code: str, obis: str, expected_uom: str, expected_period: str
) -> None:
    xml = _build_xml(
        channels=[{"obis": obis, "scaler": "0", "unit": unit_code}],
        reading_entries=[{"obis": obis, "readings": [reading(value="100")]}],
    )
    root = ET.fromstring(xml)
    assert not list(SCHEMA.iter_errors(xml))
    assert _text(root, "uom") == expected_uom
    assert _text(root, "measurementPeriod") == expected_period
    assert _text(root, "scaler") == "0"


def test_vde_conversion_rejects_missing_channel_metadata() -> None:
    info, point, details, readings, logs = _models(
        channels=[{"obis": "0100020800ff", "scaler": "0", "unit": "30"}],
        reading_entries=[{"obis": "0100010800ff", "readings": [reading(value="100")]}],
    )
    with pytest.raises(ValueError, match="No channel metadata"):
        build_vde_usage_points(
            smgw_info=info,
            usage_point=point,
            usage_point_info=details,
            readings=readings,
            logs=logs,
        )


def test_vde_conversion_requires_meter_id_when_usage_point_has_multiple_meters() -> None:
    info, point, details, readings, logs = _models()
    from smgw_theben_conexa.models import Meter

    point.meter.append(Meter(meter_id="TESTMETER0002"))
    kwargs = {
        "smgw_info": info,
        "usage_point": point,
        "usage_point_info": details,
        "readings": readings,
        "logs": logs,
    }
    with pytest.raises(ValueError, match="unique meter"):
        build_vde_usage_points(**kwargs)

    xml = to_vde_xml(**kwargs, meter_id="TESTMETER0002")
    root = ET.fromstring(xml)
    assert not list(SCHEMA.iter_errors(xml))
    assert _text(root, "meterId") == "TESTMETER0002"
    assert _text(root, "qualifiedLogicalName") == "0100010800ff.TESTMETER0002.sm"


def test_vde_usage_points_object_and_renderer_can_be_used_separately() -> None:
    info, point, details, readings, logs = _models()
    document = build_vde_usage_points(
        smgw_info=info,
        usage_point=point,
        usage_point_info=details,
        readings=readings,
        logs=logs,
    )
    rendered = render_vde_xml(document)

    assert document.generator_version.startswith("smgw-theben-conexa ")
    assert rendered.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert 'xmlns="http://vde.de/AR_2418-6.xsd"' in rendered
    assert 'xmlns:espi="http://naesb.org/espi"' in rendered


def test_non_origin_database_uses_taf_suffix_for_qualified_logical_name() -> None:
    info, point, details, readings, logs = _models(
        channels=[{"obis": "0100010800ff", "scaler": "0", "unit": "30"}]
    )
    derived_payload = usage_point_info_payload(
        usage_point_id="TEST.taf7.sm",
        databases=[
            {
                "database": "derived",
                "channels": [{"obis": "0100010800ff", "scaler": "0", "unit": "30"}],
            }
        ],
    )
    derived = _parse_usage_point_info(derived_payload)
    xml = to_vde_xml(
        smgw_info=info,
        usage_point=point,
        usage_point_info=derived,
        readings=readings,
        logs=logs,
        database=DatabaseType.DERIVED,
    )
    assert not list(SCHEMA.iter_errors(xml))
    assert _text(ET.fromstring(xml), "qualifiedLogicalName") == "0100010800ff.taf7.sm"


@pytest.mark.parametrize(
    ("raw", "expected_fnn", "expected_ptb"),
    [
        ("e002000000000000", None, 3),
        ("a000000020883800", "a000000020883800", 0),
        ("a0000000208a3800", "a0000000208a3800", 0),
        ("0000000000000000", "0000000000000000", 0),
        ("bad", "bad", 0),
    ],
)
def test_status_word_mapping(raw: str, expected_fnn: str | None, expected_ptb: int) -> None:
    assert _status_fields(raw) == (expected_fnn, expected_ptb)


def test_tru_di_application_license_snapshot_is_byte_exact() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "smgw_theben_conexa"
        / "vde2418"
        / "LICENSE.TRuDI-Application.txt"
    )
    data = path.read_bytes()

    assert len(data) == 1181
    assert sha256(data).hexdigest() == (
        "99302b716e1009a7c63016a56ca882f7a4205a0825de53ea6633fbe4b6a70718"
    )
    assert data.startswith(b"Lizenz\nCopyright (c) Arbeitskreis Bundesdisplay\n")
    assert data.endswith(b"VERWENDUNG DER SOFTWARE ENTSTANDEN.\n")
    assert b"\r\n" not in data
