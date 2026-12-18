"""Synthetic IF_GW_CON payloads used by the test suite.

The shapes mirror real gateway responses, but all identifiers and values are
fictitious. No real meter data is stored in this repository's tests.
"""

from __future__ import annotations

from typing import Any


def firmware_info(
    component: str = "Firmware",
    version: str = "v3.87.0-cc",
    firmware_hash: str = "a" * 64,
) -> dict[str, str]:
    return {"component": component, "version": version, "hash": firmware_hash}


def smgw_info_payload(
    *,
    smgw_id: str = "ETHE-TEST-0001",
    state: str = "a0000000",
    gateway_time: str = "2026-01-15T10:30:00Z",
    firmware: dict[str, str] | None = None,
    certificates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "elapsed-time": "42 milliseconds",
        "method": "smgw-info",
        "version": "1.2.0",
        "smgw-info": {
            "smgw-id": smgw_id,
            "smgw-state": state,
            "smgw-time": gateway_time,
            "firmware-info": firmware_info() if firmware is None else firmware,
            "certificates": (
                {
                    "han": {"tls": "2d2d2d"},
                    "wan": [{"cert-index": "0", "sig": "3082", "sub-ca": "3083"}],
                }
                if certificates is None
                else certificates
            ),
        },
    }


def usage_point(
    *,
    usage_point_id: str = "TEST.taf1.sm",
    name: str = "Haushalt TAF 1",
    taf_number: str = "1",
    taf_state: str = "running",
    meter_id: str = "TESTMETER0001",
    billing_period_count: int = 1,
    use_legacy_billing_key: bool = False,
) -> dict[str, Any]:
    periods = [
        {
            "start-time": f"2026-01-{day:02d}T00:00:00Z",
            "end-time": f"2026-01-{day:02d}T00:15:00Z",
        }
        for day in range(1, billing_period_count + 1)
    ]
    result = {
        "usage-point-id": usage_point_id,
        "usage-point-name": name,
        "metering-point-id": "DE0000000000000000000000000TEST",
        "taf-number": taf_number,
        "taf-state": taf_state,
        "start-time": "2025-01-01T00:00:00Z",
        "end-time": "",
        "capture-time": "00:00:00",
        "delivery-id": "emt-test",
        "on-demand-profile-configured": "true",
        ("billing-periods" if use_legacy_billing_key else "billing-Periods"): periods,
        "meter": [{"meter-id": meter_id}],
    }
    return result


def user_info_payload(points: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if points is None:
        points = [
            usage_point(
                usage_point_id="TEST.taf1.sm",
                name="Haushalt TAF 1",
                taf_number="1",
                taf_state="running",
            ),
            usage_point(
                usage_point_id="TEST.taf7.sm",
                name="Haushalt TAF 7",
                taf_number="7",
                taf_state="running",
                meter_id="TESTMETER0002",
                billing_period_count=2,
            ),
        ]
    return {
        "elapsed-time": "7 milliseconds",
        "method": "user-info",
        "version": "1.2.0",
        "user-info": {"usage-points": points},
    }


def usage_point_info_payload(
    *,
    usage_point_id: str = "TEST.taf1.sm",
    name: str = "Haushalt TAF 1",
    databases: list[dict[str, Any]] | None = None,
    emts: list[str] | None = None,
) -> dict[str, Any]:
    if databases is None:
        databases = [
            {
                "database": "origin",
                "channels": [
                    {"obis": "0100010800ff", "scaler": "-1", "unit": "30"},
                    {"obis": "0100020800ff", "scaler": "0", "unit": "30"},
                ],
            }
        ]
    return {
        "elapsed-time": "11 milliseconds",
        "method": "usage-point-info",
        "version": "1.2.0",
        "usage-point-info": {
            "usage-point-id": usage_point_id,
            "usage-point-name": name,
            "taf-profile": "3082116b06092a8648",
            "transparency-bit": "true",
            "emts": ["emt-test.sm"] if emts is None else emts,
            "databases": databases,
        },
    }


def reading(
    *,
    value: str = "1234567",
    capture_time: str = "2026-01-15T10:29:57Z",
    target_time: str = "2026-01-15T10:30:00Z",
    signature: str | None = None,
) -> dict[str, Any]:
    return {
        "capture-time": capture_time,
        "target-time": target_time,
        "value": value,
        "cosem-status": "e002000000000000",
        "meter-status": "00000000",
        "smgw-status": "e0020000",
        "owner-number": "taf1.sm",
        "signature": signature,
    }


def readings_payload(channels: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if channels is None:
        channels = [
            {
                "obis": "0100010800ff",
                "readings": [reading()],
            }
        ]
    return {
        "elapsed-time": "15 milliseconds",
        "method": "readings",
        "version": "1.2.0",
        "readings": {"channels": channels, "records": str(len(channels))},
    }


def log_entry(
    *,
    index: str = "100",
    event_id: str = "16001",
    message: str = "Beispiel-Logeintrag",
) -> dict[str, Any]:
    return {
        "index": index,
        "record-number": "R-100",
        "event-id": event_id,
        "event-sub-id": "0",
        "level": "1",
        "outcome": "0",
        "vendor-id": "BSI",
        "subject-identity": "TEST.taf1.sm",
        "user-identity": "TEST.consumer.sm",
        "time": "2026-01-15T10:00:00Z",
        "message": message,
        "version": "1",
    }


def log_payload(entries: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if entries is None:
        entries = [log_entry()]
    return {
        "elapsed-time": "8 milliseconds",
        "method": "log",
        "version": "1.2.0",
        "log": {"entries": entries, "records": str(len(entries))},
    }


def self_test_payload() -> dict[str, Any]:
    return {
        "elapsed-time": "5 milliseconds",
        "method": "self-test",
        "version": "1.2.0",
    }
