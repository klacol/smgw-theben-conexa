"""Tests for the Medium/OBIS reference catalog"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from smgw_theben_conexa import (
    MEDIUM_LABELS,
    OBIS_CODE_DEFINITIONS,
    EnergyDirection,
    Medium,
    ObisCodeType,
    lookup_obis_code,
    medium_from_obis_code,
    parse_obis_code,
)


def test_medium_enum_matches_obis_group_a_values() -> None:
    assert [(member.name, member.value) for member in Medium] == [
        ("ABSTRACT", 0),
        ("ELECTRICITY", 1),
        ("HEAT_COST_ALLOCATOR", 4),
        ("COOLING", 5),
        ("HEAT", 6),
        ("GAS", 7),
        ("COLD_WATER", 8),
        ("HOT_WATER", 9),
        ("OTHER", 15),
    ]
    assert len(MEDIUM_LABELS) == 9
    assert MEDIUM_LABELS[Medium.ELECTRICITY] == "Elektrizität / Strom"
    assert MEDIUM_LABELS[Medium.HEAT] == "Wärme"
    assert MEDIUM_LABELS[Medium.HOT_WATER] == "Warmwasser"
    assert MEDIUM_LABELS[Medium.OTHER] == "Sonstige Medien"


def test_energy_direction_enum_matches_energy_manager_values() -> None:
    assert [(member.name, member.value) for member in EnergyDirection] == [
        ("CONSUMPTION", 1),
        ("FEED_IN", 2),
        ("PRODUCTION", 3),
        ("CHARGING", 4),
        ("DISCHARGING", 5),
    ]


def test_obis_code_type_enum_contains_all_energy_manager_categories() -> None:
    assert [(member.name, member.value) for member in ObisCodeType] == [
        ("ENERGY_TOTAL_CONSUMPTION", 1),
        ("ENERGY_TOTAL_FEED_IN", 2),
        ("POWER_CURRENT", 3),
        ("VOLTAGE_L1", 4),
        ("VOLTAGE_L2", 5),
        ("VOLTAGE_L3", 6),
        ("CURRENT_L1", 7),
        ("CURRENT_L2", 8),
        ("CURRENT_L3", 9),
        ("POWER_FACTOR", 10),
        ("FREQUENCY", 11),
        ("HEAT_ENERGY_TOTAL", 20),
        ("HEAT_TEMPERATURE_FLOW", 21),
        ("HEAT_TEMPERATURE_RETURN", 22),
        ("HEAT_FLOW_RATE", 23),
        ("HEAT_POWER_CURRENT", 24),
        ("GAS_VOLUME_TOTAL", 30),
        ("GAS_FLOW_RATE", 31),
        ("WATER_VOLUME_TOTAL", 40),
        ("OTHER", 99),
    ]
    assert len(ObisCodeType) == 20


def test_catalog_contains_all_13_electricity_standard_definitions() -> None:
    assert isinstance(OBIS_CODE_DEFINITIONS, tuple)
    assert [definition.short_code for definition in OBIS_CODE_DEFINITIONS] == [
        "1.8.0",
        "1.8.1",
        "1.8.2",
        "1.7.0",
        "2.8.0",
        "2.8.1",
        "2.8.2",
        "2.7.0",
        "16.7.0",
        "3.8.0",
        "4.8.0",
        "0.0.0",
        "96.1.0",
    ]
    assert len({definition.hex_code for definition in OBIS_CODE_DEFINITIONS}) == 13


@pytest.mark.parametrize("definition", OBIS_CODE_DEFINITIONS)
def test_every_catalog_definition_is_standard_consistent_and_roundtrips(
    definition,
) -> None:
    parts = definition.parts
    assert definition.medium is Medium.ELECTRICITY
    assert definition.is_standard is True
    assert definition.is_active is True
    assert definition.channel == 0
    assert parts.to_short_string() == definition.short_code
    assert parts.to_hex_string() == definition.hex_code
    assert parse_obis_code(definition.obis_code) == parts
    assert lookup_obis_code(definition.short_code) is definition


def test_lookup_accepts_short_full_and_hex_notation() -> None:
    short = lookup_obis_code("1.8.0")
    full = lookup_obis_code("1-0:1.8.0*255")
    hex_code = lookup_obis_code("0100010800FF")
    with_spaces = lookup_obis_code(" 0100010800ff ")

    assert short is not None
    assert short is full is hex_code is with_spaces
    assert short.name == "Wirkenergie Bezug gesamt"
    assert short.unit == "kWh"
    assert short.code_type is ObisCodeType.ENERGY_TOTAL_CONSUMPTION
    assert short.direction is EnergyDirection.CONSUMPTION
    assert short.is_cumulative is True
    assert short.is_instantaneous is False
    assert short.tariff_register == 0
    assert short.measured_quantity == 1
    assert short.measurement_type == 8
    assert short.description == "Kumulierter Zählerstand für bezogene Wirkenergie (Hauptzähler)"
    assert short.usage == "Abrechnung, Hauptzählerstand"
    assert short.min_value is None
    assert short.max_value is None


def test_lookup_feed_in_and_saldiert_entries_preserve_source_semantics() -> None:
    feed_in = lookup_obis_code("2.8.0")
    assert feed_in is not None
    assert feed_in.name == "Wirkenergie Lieferung gesamt"
    assert feed_in.code_type is ObisCodeType.ENERGY_TOTAL_FEED_IN
    assert feed_in.direction is EnergyDirection.PRODUCTION
    assert feed_in.unit == "kWh"

    balanced_power = lookup_obis_code("16.7.0")
    assert balanced_power is not None
    assert balanced_power.name == "Momentane Gesamtwirkleistung (saldiert)"
    assert balanced_power.direction is None
    assert balanced_power.is_instantaneous is True
    assert balanced_power.is_cumulative is False
    assert balanced_power.unit == "kW"


def test_tariff_and_reactive_energy_entries() -> None:
    ht = lookup_obis_code("1-0:1.8.1*255")
    nt = lookup_obis_code("0100010802ff")
    reactive = lookup_obis_code("3.8.0")

    assert ht is not None and ht.tariff_register == 1
    assert "(HT)" in ht.name and ht.is_cumulative is True
    assert nt is not None and nt.tariff_register == 2
    assert "(NT)" in nt.name
    assert reactive is not None
    assert reactive.unit == "kvarh"
    assert reactive.name == "Blindenergie Bezug gesamt"


def test_identity_entries_have_empty_unit_and_no_direction() -> None:
    meter_id = lookup_obis_code("0.0.0")
    serial = lookup_obis_code("96.1.0")

    assert meter_id is not None
    assert meter_id.name == "Zählernummer / Geräte-ID"
    assert meter_id.unit == ""
    assert meter_id.direction is None
    assert serial is not None
    assert serial.name == "Seriennummer des Zählers"
    assert serial.unit == ""
    assert serial.direction is None


def test_medium_argument_controls_short_notation_lookup() -> None:
    assert lookup_obis_code("1.8.0", medium=Medium.HEAT) is None
    assert lookup_obis_code("1.8.0", medium=Medium.ELECTRICITY) is lookup_obis_code("1.8.0")
    assert lookup_obis_code("1-0:1.8.0*255", medium=Medium.GAS) is lookup_obis_code("1.8.0")


def test_unknown_or_invalid_lookup_returns_none() -> None:
    assert lookup_obis_code("0100630700ff") is None
    assert lookup_obis_code("6-0:1.8.0*255") is None
    assert lookup_obis_code("not-an-obis") is None
    assert lookup_obis_code("") is None
    assert lookup_obis_code(123) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("0100010800ff", Medium.ELECTRICITY),
        ("1.8.0", Medium.ELECTRICITY),
        ("2.8.0", Medium.ELECTRICITY),
        ("0600010800ff", Medium.HEAT),
        ("7-0:1.8.0*255", Medium.GAS),
        ("0400010800ff", Medium.HEAT_COST_ALLOCATOR),
        ("0500010800ff", Medium.COOLING),
        ("0800010800ff", Medium.COLD_WATER),
        ("0900010800ff", Medium.HOT_WATER),
        ("0f00010800ff", Medium.OTHER),
        ("0000010800ff", Medium.ABSTRACT),
    ],
)
def test_medium_from_obis_code(code: str, expected: Medium) -> None:
    assert medium_from_obis_code(code) is expected


def test_medium_from_obis_code_handles_defaults_and_unknown_values() -> None:
    assert medium_from_obis_code("1.8.0", default_medium=6) is Medium.HEAT
    assert medium_from_obis_code("ffffffffffff") is None  # group A = 255 is not in the enum
    assert medium_from_obis_code("not-an-obis") is None


def test_definitions_are_immutable() -> None:
    definition = OBIS_CODE_DEFINITIONS[0]

    with pytest.raises(FrozenInstanceError):
        definition.name = "changed"  # type: ignore[misc]
