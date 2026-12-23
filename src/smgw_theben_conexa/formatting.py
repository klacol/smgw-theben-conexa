"""German display formatting shared by the CLI and discovery results."""

from __future__ import annotations

from decimal import Decimal

from .units import display_unit_name, scale_reading


def format_decimal(value: Decimal) -> str:
    """Format a Decimal with German thousands separator and decimal comma."""

    raw = format(value, "f")
    sign = ""
    if raw.startswith("-"):
        sign, raw = "-", raw[1:]
    whole, separator, fraction = raw.partition(".")
    fraction = fraction.rstrip("0")
    if not fraction:
        separator = ""
    grouped = f"{int(whole):,}".replace(",", ".")
    result = f"{sign}{grouped}{',' + fraction if separator else ''}"
    return "0" if result == "-0" else result


def format_scale_factor(raw: str) -> str:
    """Show the applied multiplier ``10**raw`` using German decimal notation."""

    try:
        exponent = int(raw)
    except (TypeError, ValueError):
        return raw or "—"
    return format(Decimal(1).scaleb(exponent), "f").replace(".", ",")


def display_value(raw_value: str, scaler: str, unit_code: str) -> tuple[str, str]:
    """Scale one raw value and return the German-formatted number and unit."""

    unit = display_unit_name(unit_code) or (f"Code {unit_code}" if unit_code else "")
    try:
        scaled = scale_reading(raw_value, scaler or "0", unit_code=unit_code)
    except (TypeError, ValueError):
        return raw_value, unit
    return format_decimal(scaled), unit


__all__ = ["display_value", "format_decimal", "format_scale_factor"]
