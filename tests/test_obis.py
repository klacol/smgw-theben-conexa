"""Tests for OBIS string/byte conversion ported from EnergyManager."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from smgw_theben_conexa import (
    OBIS_BYTE_LENGTH,
    ObisCodeParts,
    obis_from_bytes,
    obis_to_bytes,
    parse_obis_code,
)


def test_parse_full_obis_preserves_all_groups() -> None:
    parts = parse_obis_code("1-0:1.8.0*255")

    assert (parts.a, parts.b, parts.c, parts.d, parts.e, parts.f) == (1, 0, 1, 8, 0, 255)
    assert parts.to_full_string() == "1-0:1.8.0*255"


def test_full_notation_without_f_uses_default_255() -> None:
    parts = parse_obis_code("1-0:1.8.0")

    assert parts.f is None
    assert parts.to_full_string() == "1-0:1.8.0*255"
    assert parts.to_hex_string() == "0100010800ff"


def test_parse_hex_obis_parses_all_six_groups() -> None:
    parts = parse_obis_code("0100010800ff")

    assert (parts.a, parts.b, parts.c, parts.d, parts.e, parts.f) == (1, 0, 1, 8, 0, 255)
    assert parts.to_full_string() == "1-0:1.8.0*255"
    assert parts.to_hex_string() == "0100010800ff"
    assert parts.to_bytes() == b"\x01\x00\x01\x08\x00\xff"


@pytest.mark.parametrize(
    ("short", "hex_value"),
    [
        ("1.8.0", "0100010800ff"),  # Bezug
        ("2.8.0", "0100020800ff"),  # Einspeisung
        ("16.7.0", "0100100700ff"),  # Wirkleistung
        ("13.7.0", "01000d0700ff"),  # Leistungsfaktor
    ],
)
def test_short_c_d_e_notation_uses_electricity_defaults(short: str, hex_value: str) -> None:
    parts = parse_obis_code(short)
    expected = bytes.fromhex(hex_value)

    assert (parts.a, parts.b, parts.c, parts.d, parts.e, parts.f) == (
        expected[0],
        expected[1],
        expected[2],
        expected[3],
        expected[4],
        None,
    )
    assert parts.to_short_string() == short
    assert parts.to_hex_string() == hex_value
    assert obis_to_bytes(short) == expected


def test_short_notation_accepts_default_medium_and_channel() -> None:
    assert obis_to_bytes("1.8.0", default_medium=2, default_channel=3).hex() == "0203010800ff"


def test_short_notation_accepts_default_f() -> None:
    assert obis_to_bytes("1.8.0", default_f=0).hex() == "010001080000"
    assert obis_to_bytes("1.8.0", default_f=1).hex() == "010001080001"


def test_legacy_four_group_notation_sets_channel_to_zero() -> None:
    parts = parse_obis_code("1.0.1.8")

    assert (parts.a, parts.b, parts.c, parts.d, parts.e) == (1, 0, 0, 1, 8)
    assert parts.to_full_string() == "1-0:0.1.8*255"
    assert parts.to_hex_string() == "0100000108ff"


def test_standard_notation_with_hexadecimal_f() -> None:
    assert parse_obis_code("01-00:01.08.00*ff").to_hex_string() == "0100010800ff"
    assert parse_obis_code("1-0:1.8.0*FF").f == 255


@pytest.mark.parametrize(("f_text", "expected"), [("0", 0), ("1", 1), ("10", 10), ("255", 255)])
def test_f_group_decimal_notation(f_text: str, expected: int) -> None:
    assert parse_obis_code(f"1-0:1.8.0*{f_text}").f == expected


def test_whitespace_is_ignored_and_hex_case_is_preserved_by_parsing_only() -> None:
    assert obis_to_bytes(" 01 00 01 08 00 ff ").hex() == "0100010800ff"
    assert parse_obis_code("0100010800FF").f == 255
    assert obis_from_bytes(b"\x01\x00\x01\x08\x00\xff") == "0100010800ff"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "abc",
        "0100010800f",
        "0100010800fff",
        "0100010800fg",
        "1-0:1.8",
        "1.8",
        "1.8.0.0.0",
        "1:2:3",
        "-1.8.0",
        "1-0:256.8.0",
        "1-0:1.8.0*256",
        "1-0:1.8.0*zz",
        "999.8.0",
    ],
)
def test_invalid_obis_strings_are_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        parse_obis_code(value)


@pytest.mark.parametrize("value", [None, 123, b"0100010800ff", ["1", "8", "0"]])
def test_non_string_obis_is_rejected(value: object) -> None:
    with pytest.raises(TypeError, match="must be a string"):
        parse_obis_code(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", ["0100010800ff", "0100020800ff", "0100100700ff", "ffffffffffff"])
def test_hex_string_to_bytes_and_back_roundtrip(value: str) -> None:
    raw = obis_to_bytes(value)

    assert len(raw) == OBIS_BYTE_LENGTH
    assert obis_from_bytes(raw) == value
    assert obis_from_bytes(bytearray(raw)) == value
    assert obis_from_bytes(memoryview(raw)) == value


@pytest.mark.parametrize(
    "value",
    [
        "0100010800ff.0551010038180402.sm",
        "0100010800FF.1test000000001.sm",
        "0100020800ff.1lgz0067285558.sm",
    ],
)
def test_cosem_logical_name_with_meter_suffix_parses_obis_prefix(value: str) -> None:
    parts = parse_obis_code(value)

    assert parts.to_hex_string() in {"0100010800ff", "0100020800ff"}
    assert parts.f == 255
    assert obis_to_bytes(value) == parts.to_bytes()


def test_parts_from_bytes_and_to_short_string() -> None:
    parts = ObisCodeParts.from_bytes(bytes.fromhex("0100020800ff"))

    assert parts == ObisCodeParts(1, 0, 2, 8, 0, 255)
    assert parts.to_short_string() == "2.8.0"
    assert parts.to_full_string() == "1-0:2.8.0*255"


@pytest.mark.parametrize("value", [b"", b"\x01", b"\x00" * 5, b"\x00" * 7, b"\x00" * 12])
def test_wrong_byte_length_is_rejected(value: bytes) -> None:
    with pytest.raises(ValueError, match="exactly 6 bytes"):
        obis_from_bytes(value)
    with pytest.raises(ValueError, match="exactly 6 bytes"):
        ObisCodeParts.from_bytes(value)


@pytest.mark.parametrize("value", ["0100010800ff", 123, [1, 0, 1, 8, 0, 255], None])
def test_non_bytes_input_is_rejected(value: object) -> None:
    with pytest.raises(TypeError, match="bytes-like|bytes, bytearray"):
        obis_from_bytes(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [-1, 256, True, 1.5, "1"])
def test_invalid_parts_are_rejected(value: object) -> None:
    with pytest.raises(ValueError):
        ObisCodeParts(1, 0, 1, 8, 0, value)  # type: ignore[arg-type]


def test_parts_are_immutable() -> None:
    parts = parse_obis_code("0100010800ff")

    with pytest.raises(FrozenInstanceError):
        parts.f = 0  # type: ignore[misc]


def test_default_f_is_validated() -> None:
    parts = parse_obis_code("1-0:1.8.0")

    with pytest.raises(ValueError, match="component f"):
        parts.to_bytes(default_f=256)
    with pytest.raises(ValueError, match="component f"):
        parts.to_full_string(default_f=-1)
