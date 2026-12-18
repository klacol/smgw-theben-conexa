"""OBIS helpers ported from EnergyManager's ``ObisCodeService``.

The CONEXA JSON interface normally represents an OBIS code as twelve hex
characters, for example ``0100010800ff`` (1.8.0 consumption). These helpers
accept that canonical gateway form as well as the common standard and short
notations and convert to/from the six raw bytes in A-F order.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

OBIS_BYTE_LENGTH = 6
_HEX_OBIS = re.compile(r"^[0-9a-fA-F]{12}$")
_FULL_OBIS = re.compile(
    r"^(?P<a>\d+)-(?P<b>\d+):(?P<c>\d+)\.(?P<d>\d+)\.(?P<e>\d+)"
    r"(?:\*(?P<f>\d+|[0-9a-fA-F]{1,2}))?$"
)


def _checked_component(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
        raise ValueError(f"OBIS component {name} must be an integer between 0 and 255")
    return value


def _parse_component(text: str, name: str, *, hexadecimal: bool = False) -> int:
    try:
        value = int(text, 16 if hexadecimal else 10)
    except ValueError as exc:
        raise ValueError(f"Invalid OBIS component {name}: {text!r}") from exc
    return _checked_component(value, name)


def _parse_f(text: str | None) -> int | None:
    if text is None:
        return None
    # Same rule as EnergyManager: alphabetic digits mean hexadecimal, pure
    # digits are decimal ("255" and "ff" both become 255).
    hexadecimal = any(character.isalpha() for character in text)
    return _parse_component(text, "f", hexadecimal=hexadecimal)


@dataclass(frozen=True, slots=True)
class ObisCodeParts:
    """The six OBIS groups A-F; F is optional for shortened notations."""

    a: int
    b: int
    c: int
    d: int
    e: int
    f: int | None = None

    def __post_init__(self) -> None:
        for name in ("a", "b", "c", "d", "e"):
            _checked_component(getattr(self, name), name)
        if self.f is not None:
            _checked_component(self.f, "f")

    def to_short_string(self) -> str:
        """Return the C.D.E short notation, e.g. ``1.8.0``."""

        return f"{self.c}.{self.d}.{self.e}"

    def to_full_string(self, default_f: int = 255) -> str:
        """Return the full A-B:C.D.E*F notation, e.g. ``1-0:1.8.0*255``."""

        f_value = _checked_component(self.f if self.f is not None else default_f, "f")
        return f"{self.a}-{self.b}:{self.c}.{self.d}.{self.e}*{f_value}"

    def to_bytes(self, default_f: int = 255) -> bytes:
        """Return the six raw bytes, using ``default_f`` when F is missing."""

        f_value = _checked_component(self.f if self.f is not None else default_f, "f")
        return bytes((self.a, self.b, self.c, self.d, self.e, f_value))

    def to_hex_string(self, default_f: int = 255) -> str:
        """Return the twelve-character lower-case hex form used by the gateway."""

        return self.to_bytes(default_f).hex()

    @classmethod
    def from_bytes(cls, value: bytes | bytearray | memoryview) -> ObisCodeParts:
        """Create parts from exactly six raw OBIS bytes (A-F order)."""

        if not isinstance(value, (bytes, bytearray, memoryview)):
            raise TypeError("OBIS bytes must be bytes, bytearray or memoryview")
        raw = bytes(value)
        if len(raw) != OBIS_BYTE_LENGTH:
            raise ValueError(f"OBIS must be exactly {OBIS_BYTE_LENGTH} bytes, got {len(raw)}")
        return cls(raw[0], raw[1], raw[2], raw[3], raw[4], raw[5])


def parse_obis_code(
    value: str,
    *,
    default_medium: int = 1,
    default_channel: int = 0,
) -> ObisCodeParts:
    """Parse an OBIS string into its six groups.

    Accepted forms mirror EnergyManager's ``ObisCodeService.TryParse``:

    * twelve hex characters, e.g. ``0100010800ff`` (case-insensitive)
    * full OBIS notation, e.g. ``1-0:1.8.0*255`` or ``01-00:01.08.00*ff``
    * short C.D.E notation, e.g. ``1.8.0`` (defaults A=1, B=0, F=None)
    * legacy A.C.D.E notation, e.g. ``1.0.1.8`` (B is set to zero)

    Args:
        value: OBIS code as a string.
        default_medium: A group for short C.D.E notation (default 1 = electricity).
        default_channel: B group for short C.D.E notation (default 0).

    Raises:
        TypeError: If ``value`` is not a string.
        ValueError: If the notation is invalid or a component is outside 0..255.
    """

    if not isinstance(value, str):
        raise TypeError("OBIS code must be a string")
    _checked_component(default_medium, "default_medium")
    _checked_component(default_channel, "default_channel")

    compact = re.sub(r"\s+", "", value)
    if not compact:
        raise ValueError("OBIS code must not be empty")

    # COSEM logical names append the meter identity, e.g.
    # "0100010800ff.1lgz0067285558.sm". The OBIS part is the leading
    # twelve hex characters; the suffix identifies the meter.
    if "." in compact:
        prefix, _, suffix = compact.partition(".")
        if suffix and _HEX_OBIS.fullmatch(prefix):
            compact = prefix

    if _HEX_OBIS.fullmatch(compact):
        return ObisCodeParts.from_bytes(bytes.fromhex(compact))

    match = _FULL_OBIS.fullmatch(compact)
    if match is not None:
        return ObisCodeParts(
            a=_parse_component(match.group("a"), "a"),
            b=_parse_component(match.group("b"), "b"),
            c=_parse_component(match.group("c"), "c"),
            d=_parse_component(match.group("d"), "d"),
            e=_parse_component(match.group("e"), "e"),
            f=_parse_f(match.group("f")),
        )

    short_parts = compact.split(".")
    if len(short_parts) == 3:
        c, d, e = (
            _parse_component(part, name)
            for name, part in zip(("c", "d", "e"), short_parts, strict=True)
        )
        return ObisCodeParts(default_medium, default_channel, c, d, e, None)

    if len(short_parts) == 4:
        a, c, d, e = (
            _parse_component(part, name)
            for name, part in zip(("a", "c", "d", "e"), short_parts, strict=True)
        )
        return ObisCodeParts(a, 0, c, d, e, None)

    raise ValueError(
        "Invalid OBIS code. Expected six-byte hex (12 hex chars), "
        "a form like '1-0:1.8.0*255' or a short form like '1.8.0'"
    )


def obis_to_bytes(
    value: str,
    *,
    default_medium: int = 1,
    default_channel: int = 0,
    default_f: int = 255,
) -> bytes:
    """Convert an OBIS string into its six raw bytes.

    Short forms such as ``1.8.0`` use ``default_medium``, ``default_channel``
    and ``default_f`` for the omitted A, B and F groups.
    """

    return parse_obis_code(
        value,
        default_medium=default_medium,
        default_channel=default_channel,
    ).to_bytes(default_f)


def obis_from_bytes(value: bytes | bytearray | memoryview) -> str:
    """Convert exactly six raw OBIS bytes into canonical lower-case hex."""

    return ObisCodeParts.from_bytes(value).to_hex_string()


__all__ = [
    "OBIS_BYTE_LENGTH",
    "ObisCodeParts",
    "obis_from_bytes",
    "obis_to_bytes",
    "parse_obis_code",
]
