"""Tests for reading scaling and CONEXA physical-unit names."""

from __future__ import annotations

from decimal import Decimal

import pytest

from smgw_theben_conexa import (
    DLMSUnit,
    Reading,
    display_unit_name,
    dlms_unit_name,
    scale_reading,
)


@pytest.mark.parametrize(
    ("raw", "scaler", "expected"),
    [
        ("16226390", -1, Decimal("1622639.0")),
        ("16226390", 2, Decimal("1622639000")),
        ("12345678", "-1", Decimal("1234567.8")),
        ("-123", -2, Decimal("-1.23")),
        ("+125", -2, Decimal("1.25")),
        ("0", -3, Decimal("0.000")),
        ("100", -2, Decimal("1.00")),
        ("123456789012345678901234567890", -1, Decimal("12345678901234567890123456789.0")),
    ],
)
def test_scale_reading_applies_powers_of_ten_exactly(
    raw: str, scaler: str, expected: Decimal
) -> None:
    assert scale_reading(raw, scaler) == expected


def test_scale_reading_accepts_integer_and_scaler_zero() -> None:
    assert scale_reading(42, 0) == Decimal(42)
    assert scale_reading(Decimal("1.25"), "2") == Decimal("125")


@pytest.mark.parametrize(
    ("value", "scaler", "error"),
    [
        ("", 0, ValueError),
        ("   ", 0, ValueError),
        ("abc", 0, ValueError),
        ("NaN", 0, ValueError),
        ("Infinity", 0, ValueError),
        ("1", "", ValueError),
        ("1", "x", ValueError),
        (None, 0, TypeError),
        (1.5, 0, TypeError),
        (True, 0, TypeError),
        ("1", True, TypeError),
        ("1", None, ValueError),
    ],
)
def test_scale_reading_rejects_invalid_inputs(value: object, scaler: object, error: type) -> None:
    with pytest.raises(error):
        scale_reading(value, scaler)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("raw", "scaler", "unit_code", "expected"),
    [
        ("12345678", -1, 30, Decimal("1234.5678")),
        ("12345678", "-1", "30", Decimal("1234.5678")),
        ("100000", -1, 32, Decimal("10.0")),
        ("50000", -1, 31, Decimal("5.0")),
        ("450", 0, 27, Decimal("450")),
        ("2301", -1, 35, Decimal("230.1")),
        ("512", -2, 33, Decimal("5.12")),
        ("1000", 0, 26, Decimal("1000")),
        ("1000", 0, 999, Decimal("1000")),
    ],
)
def test_scale_reading_with_unit_code_uses_display_convention(
    raw: str, scaler: str, unit_code: int | str, expected: Decimal
) -> None:
    assert scale_reading(raw, scaler, unit_code=unit_code) == expected


@pytest.mark.parametrize(
    ("code", "symbol", "display"),
    [
        (30, "Wh", "kWh"),
        ("30", "Wh", "kWh"),
        (27, "W", "W"),
        (31, "VAh", "kVAh"),
        (32, "varh", "kvarh"),
        (33, "A", "A"),
        (35, "V", "V"),
        (44, "Hz", "Hz"),
        (25, "J", "J"),
        (26, "J/h", "J/h"),
        (34, "C", "C"),
        (8, "°", "°"),
        (70, "dBm", "dBm"),
    ],
)
def test_unit_names(code: int | str, symbol: str, display: str) -> None:
    assert dlms_unit_name(code) == symbol
    assert display_unit_name(code) == display


@pytest.mark.parametrize("code", [None, "", "  ", "unknown", 0, 999, True])
def test_unknown_unit_codes_return_none(code: object) -> None:
    assert dlms_unit_name(code) is None  # type: ignore[arg-type]
    assert display_unit_name(code) is None  # type: ignore[arg-type]


def test_reading_scaled_value_delegates_to_scale_helper() -> None:
    reading = Reading(
        capture_time="2026-12-18T16:00:00Z",
        target_time="2026-12-18T16:00:00Z",
        value="12345678",
        cosem_status="",
        meter_status="",
        smgw_status="",
        owner_number="1",
    )

    assert reading.scaled_value("-1") == Decimal("1234567.8")
    assert reading.scaled_value("-1", unit_code=30) == Decimal("1234.5678")


def test_dlms_units_come_from_obis_parser() -> None:
    assert DLMSUnit.from_raw("30") is DLMSUnit.WATT_HOUR
    assert DLMSUnit.WATT_HOUR.is_kilo_energy is True
    assert DLMSUnit.WATT.is_kilo_energy is False
