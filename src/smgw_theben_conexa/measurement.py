"""Scaling helpers and unit names for CONEXA readings.

The CONEXA physical-unit codes are mapped according to the Theben TRuDI HAN
adapter (``ePhysicalUnits`` -> VDE-AR-E 2418-6 / ESPI ``Uom``). Energy values
are displayed in kilo units (kWh, kVAh, kvarh), matching the established HA
integration; the raw gateway symbol is available via ``dlms_unit_name()``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class UnitInfo:
    """A known CONEXA physical-unit code."""

    symbol: str
    display_unit: str
    exponent_adjust: int = 0
    vde_uom: int | None = None


_UNIT_W = UnitInfo("W", "W", vde_uom=38)
_UNIT_VAR = UnitInfo("var", "var", vde_uom=63)

DLMS_UNITS: MappingProxyType[int, UnitInfo] = MappingProxyType(
    {
        8: UnitInfo("°", "°", vde_uom=9),
        # theben-conexa-smgw 0.4.5 maps 26 to J; DLMS defines 26 as J/h.
        # Source: https://gitlab.com/michael.dluhosch/theben-conexa-smgw
        # See src/theben_conexa_smgw/smgw.py#L263 in that package.
        26: UnitInfo("J", "J", vde_uom=31),
        27: _UNIT_W,
        28: UnitInfo("VA", "VA", vde_uom=61),
        29: _UNIT_VAR,
        30: UnitInfo("Wh", "kWh", -3, vde_uom=72),
        31: UnitInfo("VAh", "kVAh", -3, vde_uom=71),
        32: UnitInfo("varh", "kvarh", -3, vde_uom=73),
        33: UnitInfo("A", "A", vde_uom=5),
        # Theben TRuDI 1.0.18.0 HAN adapter maps ePhysicalUnits.C (34) to Joule.
        # DLMS defines 34 as Coulomb (C).
        34: UnitInfo("J", "J", vde_uom=31),
        35: UnitInfo("V", "V", vde_uom=29),
        44: UnitInfo("Hz", "Hz", vde_uom=33),
    }
)

_DLMS_UNIT_NAMES: MappingProxyType[int, str] = MappingProxyType(
    {code: info.symbol for code, info in DLMS_UNITS.items()}
)


def _unit_code(code: int | str | None) -> int | None:
    if code is None or isinstance(code, bool):
        return None
    try:
        return code if isinstance(code, int) else int(str(code).strip(), 10)
    except ValueError:
        return None


def dlms_unit_name(code: int | str | None) -> str | None:
    """Return the physical unit symbol of a CONEXA unit code (e.g. ``Wh``)."""

    numeric = _unit_code(code)
    return None if numeric is None else _DLMS_UNIT_NAMES.get(numeric)


def display_unit_name(code: int | str | None) -> str | None:
    """Return the display unit (e.g. ``kWh``) for a CONEXA unit code."""

    numeric = _unit_code(code)
    if numeric is None:
        return None
    info = DLMS_UNITS.get(numeric)
    return None if info is None else info.display_unit


def scale_reading(
    value: str | int | Decimal,
    scaler: int | str,
    *,
    unit_code: int | str | None = None,
) -> Decimal:
    """Apply a CONEXA scaler (power of ten) and an optional unit adjustment.

    Without ``unit_code`` the raw value in the gateway's physical unit is
    returned (``value * 10**scaler``). Pass the channel's unit code to apply
    the display convention for energy: Wh/VAh/varh become kWh/kVAh/kvarh.

    Examples:
        scale_reading("16226390", -1) -> Decimal("1622639.0")
        scale_reading("12345678", -1, unit_code=30) -> Decimal("1234.5678")

    Args:
        value: Raw signed decimal string from the gateway, or an int/Decimal.
        scaler: Power of ten as reported by ``usage-point-info``.
        unit_code: Optional CONEXA unit code from ``Channel.unit``.

    Returns:
        The exact scaled value as :class:`decimal.Decimal`.

    Raises:
        TypeError: If value or scaler has an unsupported type.
        ValueError: If value is not finite or a valid decimal, or scaler is invalid.
    """

    if isinstance(value, bool):
        raise TypeError("value must be a decimal string, int or Decimal")
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("reading value must not be empty")
        try:
            amount = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"reading value is not a valid decimal: {value!r}") from exc
    else:
        raise TypeError("value must be a decimal string, int or Decimal")
    if not amount.is_finite():
        raise ValueError(f"reading value must be finite: {value!r}")

    if isinstance(scaler, bool):
        raise TypeError("scaler must be an integer or integer string")
    try:
        exponent = int(scaler) if isinstance(scaler, int) else int(str(scaler).strip(), 10)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"scaler must be an integer: {scaler!r}") from exc

    if unit_code is not None:
        numeric_unit = _unit_code(unit_code)
        info = DLMS_UNITS.get(numeric_unit) if numeric_unit is not None else None
        if info is not None:
            exponent += info.exponent_adjust

    # Preserve all input digits even for unusually long register values.
    with localcontext() as context:
        context.prec = max(context.prec, len(amount.as_tuple().digits) + abs(exponent) + 4)
        return amount.scaleb(exponent)


__all__ = [
    "DLMS_UNITS",
    "UnitInfo",
    "display_unit_name",
    "dlms_unit_name",
    "scale_reading",
]
