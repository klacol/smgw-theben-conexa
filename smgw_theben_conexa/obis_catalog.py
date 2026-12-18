"""Standard OBIS and medium code catalog from EnergyManager.

The enum values and the electricity standard definitions are a faithful port of
EnergyManager's ``Medium``, ``EnergyDirection``, ``ObisCodeType`` and
``ObisCodeSeeder.GetStandardObisCodes()``. They are reference data and do not
restrict which OBIS codes the client accepts from a gateway.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from types import MappingProxyType

from .obis import ObisCodeParts, parse_obis_code


class Medium(IntEnum):
    """Medium code (OBIS group A) according to IEC 62056-61."""

    ABSTRACT = 0
    ELECTRICITY = 1
    HEAT = 6
    GAS = 7
    WATER = 8
    COMPRESSED_AIR = 9


class EnergyDirection(IntEnum):
    """Energy-flow direction used by the EnergyManager catalog."""

    CONSUMPTION = 1
    FEED_IN = 2
    PRODUCTION = 3
    CHARGING = 4
    DISCHARGING = 5


class ObisCodeType(IntEnum):
    """Semantic OBIS code categories used by the EnergyManager catalog."""

    ENERGY_TOTAL_CONSUMPTION = 1
    ENERGY_TOTAL_FEED_IN = 2
    POWER_CURRENT = 3
    VOLTAGE_L1 = 4
    VOLTAGE_L2 = 5
    VOLTAGE_L3 = 6
    CURRENT_L1 = 7
    CURRENT_L2 = 8
    CURRENT_L3 = 9
    POWER_FACTOR = 10
    FREQUENCY = 11
    HEAT_ENERGY_TOTAL = 20
    HEAT_TEMPERATURE_FLOW = 21
    HEAT_TEMPERATURE_RETURN = 22
    HEAT_FLOW_RATE = 23
    HEAT_POWER_CURRENT = 24
    GAS_VOLUME_TOTAL = 30
    GAS_FLOW_RATE = 31
    WATER_VOLUME_TOTAL = 40
    OTHER = 99


MEDIUM_LABELS: MappingProxyType[Medium, str] = MappingProxyType(
    {
        Medium.ABSTRACT: "Kein Medium / nicht spezifiziert",
        Medium.ELECTRICITY: "Elektrizität / Strom",
        Medium.HEAT: "Wärme / Kälte",
        Medium.GAS: "Gas",
        Medium.WATER: "Wasser",
        Medium.COMPRESSED_AIR: "Pressluft",
    }
)


@dataclass(frozen=True, slots=True)
class ObisCodeDefinition:
    """One entry of the EnergyManager OBIS code catalog."""

    obis_code: str
    short_code: str
    name: str
    description: str
    medium: Medium
    channel: int
    measured_quantity: int
    measurement_type: int
    tariff_register: int
    unit: str
    code_type: ObisCodeType
    direction: EnergyDirection | None
    is_time_series: bool
    is_instantaneous: bool
    is_cumulative: bool
    usage: str
    min_value: float | None
    max_value: float | None
    is_standard: bool
    is_active: bool

    @property
    def parts(self) -> ObisCodeParts:
        """Parsed OBIS groups of this definition."""

        return parse_obis_code(self.obis_code)

    @property
    def hex_code(self) -> str:
        """Canonical lower-case hex form used by the gateway."""

        return self.parts.to_hex_string()


OBIS_CODE_DEFINITIONS: tuple[ObisCodeDefinition, ...] = (
    ObisCodeDefinition(
        obis_code="1-0:1.8.0*255",
        short_code="1.8.0",
        name="Wirkenergie Bezug gesamt",
        description="Kumulierter Zählerstand für bezogene Wirkenergie (Hauptzähler)",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=1,
        measurement_type=8,
        tariff_register=0,
        unit="kWh",
        code_type=ObisCodeType.ENERGY_TOTAL_CONSUMPTION,
        direction=EnergyDirection.CONSUMPTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Abrechnung, Hauptzählerstand",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:1.8.1*255",
        short_code="1.8.1",
        name="Wirkenergie Bezug Tarif 1 (HT)",
        description="Hochtarif (HT) - typisch tagsüber",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=1,
        measurement_type=8,
        tariff_register=1,
        unit="kWh",
        code_type=ObisCodeType.ENERGY_TOTAL_CONSUMPTION,
        direction=EnergyDirection.CONSUMPTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Tarifabrechnung HT/NT",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:1.8.2*255",
        short_code="1.8.2",
        name="Wirkenergie Bezug Tarif 2 (NT)",
        description="Niedertarif (NT) - typisch nachts",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=1,
        measurement_type=8,
        tariff_register=2,
        unit="kWh",
        code_type=ObisCodeType.ENERGY_TOTAL_CONSUMPTION,
        direction=EnergyDirection.CONSUMPTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Tarifabrechnung HT/NT",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:1.7.0*255",
        short_code="1.7.0",
        name="Momentane Wirkleistung Bezug",
        description="Aktuelle Leistungsaufnahme in kW",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=1,
        measurement_type=7,
        tariff_register=0,
        unit="kW",
        code_type=ObisCodeType.POWER_CURRENT,
        direction=EnergyDirection.CONSUMPTION,
        is_time_series=False,
        is_instantaneous=True,
        is_cumulative=False,
        usage="Live-Monitoring, Optimierung",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:2.8.0*255",
        short_code="2.8.0",
        name="Wirkenergie Lieferung gesamt",
        description="Kumulierter Zählerstand für eingespeiste Wirkenergie (PV-Überschuss)",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=2,
        measurement_type=8,
        tariff_register=0,
        unit="kWh",
        code_type=ObisCodeType.ENERGY_TOTAL_FEED_IN,
        direction=EnergyDirection.PRODUCTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Abrechnung, PV-Einspeisung",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:2.8.1*255",
        short_code="2.8.1",
        name="Wirkenergie Lieferung Tarif 1 (HT)",
        description="Hochtarif (HT) - Einspeisung tagsüber",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=2,
        measurement_type=8,
        tariff_register=1,
        unit="kWh",
        code_type=ObisCodeType.ENERGY_TOTAL_FEED_IN,
        direction=EnergyDirection.PRODUCTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Tarifabrechnung Einspeisung",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:2.8.2*255",
        short_code="2.8.2",
        name="Wirkenergie Lieferung Tarif 2 (NT)",
        description="Niedertarif (NT) - Einspeisung nachts",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=2,
        measurement_type=8,
        tariff_register=2,
        unit="kWh",
        code_type=ObisCodeType.ENERGY_TOTAL_FEED_IN,
        direction=EnergyDirection.PRODUCTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Tarifabrechnung Einspeisung",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:2.7.0*255",
        short_code="2.7.0",
        name="Momentane Wirkleistung Lieferung",
        description="Aktuelle Einspeiseleistung in kW",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=2,
        measurement_type=7,
        tariff_register=0,
        unit="kW",
        code_type=ObisCodeType.POWER_CURRENT,
        direction=EnergyDirection.PRODUCTION,
        is_time_series=False,
        is_instantaneous=True,
        is_cumulative=False,
        usage="Live-Monitoring PV-Anlage",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:16.7.0*255",
        short_code="16.7.0",
        name="Momentane Gesamtwirkleistung (saldiert)",
        description="Aktuelle Gesamtleistung (Bezug positiv, Einspeisung negativ)",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=16,
        measurement_type=7,
        tariff_register=0,
        unit="kW",
        code_type=ObisCodeType.POWER_CURRENT,
        direction=None,
        is_time_series=False,
        is_instantaneous=True,
        is_cumulative=False,
        usage="Live-Monitoring, Optimierung",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:3.8.0*255",
        short_code="3.8.0",
        name="Blindenergie Bezug gesamt",
        description="Kumulierte induktive Blindenergie",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=3,
        measurement_type=8,
        tariff_register=0,
        unit="kvarh",
        code_type=ObisCodeType.ENERGY_TOTAL_CONSUMPTION,
        direction=EnergyDirection.CONSUMPTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Netzqualität, Leistungsfaktor",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:4.8.0*255",
        short_code="4.8.0",
        name="Blindenergie Lieferung gesamt",
        description="Kumulierte kapazitive Blindenergie",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=4,
        measurement_type=8,
        tariff_register=0,
        unit="kvarh",
        code_type=ObisCodeType.ENERGY_TOTAL_FEED_IN,
        direction=EnergyDirection.PRODUCTION,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=True,
        usage="Netzqualität, Leistungsfaktor",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:0.0.0*255",
        short_code="0.0.0",
        name="Zählernummer / Geräte-ID",
        description="Eindeutige Identifikation des Zählers",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=0,
        measurement_type=0,
        tariff_register=0,
        unit="",
        code_type=ObisCodeType.ENERGY_TOTAL_CONSUMPTION,
        direction=None,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=False,
        usage="Zähleridentifikation",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
    ObisCodeDefinition(
        obis_code="1-0:96.1.0*255",
        short_code="96.1.0",
        name="Seriennummer des Zählers",
        description="Herstellerspezifische Seriennummer",
        medium=Medium.ELECTRICITY,
        channel=0,
        measured_quantity=96,
        measurement_type=1,
        tariff_register=0,
        unit="",
        code_type=ObisCodeType.ENERGY_TOTAL_CONSUMPTION,
        direction=None,
        is_time_series=False,
        is_instantaneous=False,
        is_cumulative=False,
        usage="Zähleridentifikation, Wartung",
        min_value=None,
        max_value=None,
        is_standard=True,
        is_active=True,
    ),
)

_OBIS_CODE_BY_HEX = MappingProxyType(
    {definition.hex_code: definition for definition in OBIS_CODE_DEFINITIONS}
)


def lookup_obis_code(
    value: str, *, medium: Medium | int | None = None
) -> ObisCodeDefinition | None:
    """Look up a standard OBIS definition by short, full or hex notation.

    ``value`` may be ``1.8.0``, ``1-0:1.8.0*255`` or ``0100010800ff``. For short
    C.D.E notation, ``medium`` supplies group A (default electricity=1).
    Unknown or invalid codes return ``None``.
    """

    default_medium = int(medium) if medium is not None else int(Medium.ELECTRICITY)
    try:
        parts = parse_obis_code(value, default_medium=default_medium)
    except (TypeError, ValueError):
        return None
    return _OBIS_CODE_BY_HEX.get(parts.to_hex_string())


def medium_from_obis_code(
    value: str, *, default_medium: int = int(Medium.ELECTRICITY), default_channel: int = 0
) -> Medium | None:
    """Return the Medium enum for group A of an OBIS code, if it is known."""

    try:
        parts = parse_obis_code(
            value, default_medium=default_medium, default_channel=default_channel
        )
        return Medium(parts.a)
    except (TypeError, ValueError):
        return None


__all__ = [
    "EnergyDirection",
    "MEDIUM_LABELS",
    "Medium",
    "OBIS_CODE_DEFINITIONS",
    "ObisCodeDefinition",
    "ObisCodeType",
    "lookup_obis_code",
    "medium_from_obis_code",
]
