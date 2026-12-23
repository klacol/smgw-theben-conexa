"""CONEXA display helpers and input validation built on :mod:`obis_parser`.

The unit codes, standard symbols and scaling rules come from
``obis_parser.DLMSUnit``. This module only adds the CONEXA display convention
(Wh/VAh/varh are displayed as kWh/kVAh/kvarh) and keeps the existing
``scale_reading`` convenience API.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from obis_parser import OBIS, DLMSUnit

_UNIT_SYMBOLS: MappingProxyType[DLMSUnit, str] = MappingProxyType(
    {
        DLMSUnit.DEGREE: "°",
        DLMSUnit.JOULE: "J",
        DLMSUnit.JOULE_PER_HOUR: "J/h",
        DLMSUnit.WATT: "W",
        DLMSUnit.VOLT_AMPERE: "VA",
        DLMSUnit.VAR: "var",
        DLMSUnit.WATT_HOUR: "Wh",
        DLMSUnit.VOLT_AMPERE_HOUR: "VAh",
        DLMSUnit.VAR_HOUR: "varh",
        DLMSUnit.AMPERE: "A",
        DLMSUnit.COULOMB: "C",
        DLMSUnit.VOLT: "V",
        DLMSUnit.HERTZ: "Hz",
        DLMSUnit.DBM: "dBm",
    }
)

# A valid-but-uncataloged OBIS code: scaling then depends only on the supplied
# unit code, just like the standalone `scale_reading()` helper always did.
_SCALER_ONLY_OBIS = OBIS(255, 255, 255, 255, 255)


def _resolved_unit(code: int | str | DLMSUnit | None) -> DLMSUnit | None:
    return DLMSUnit.from_raw(code)


def dlms_unit_name(code: int | str | DLMSUnit | None) -> str | None:
    """Return the standard DLMS symbol for a unit code (e.g. ``Wh``)."""

    unit = _resolved_unit(code)
    return None if unit is None else _UNIT_SYMBOLS.get(unit)


def display_unit_name(code: int | str | DLMSUnit | None) -> str | None:
    """Return the CONEXA display unit (e.g. ``kWh``) for a unit code."""

    unit = _resolved_unit(code)
    if unit is None:
        return None
    symbol = _UNIT_SYMBOLS.get(unit)
    if symbol is None:
        return None
    return f"k{symbol}" if unit.is_kilo_energy else symbol


def scale_reading(
    value: str | int | Decimal,
    scaler: int | str,
    *,
    unit_code: int | str | DLMSUnit | None = None,
) -> Decimal:
    """Apply a CONEXA scaler and optional unit adjustment using obis-parser.

    Input validation and the ``Decimal`` return type remain compatible with the
    former project-local helper. The actual scaling and the kWh/kVAh/kvarh
    convention come from :meth:`obis_parser.OBIS.scale_value`.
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

    return _SCALER_ONLY_OBIS.scale_value(amount, exponent, unit_code)


__all__ = [
    "display_unit_name",
    "dlms_unit_name",
    "scale_reading",
]
