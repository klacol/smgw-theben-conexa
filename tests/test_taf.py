"""Tests for the TAF name dictionary."""

from __future__ import annotations

import pytest

from smgw_theben_conexa import TAF_NAMES, taf_name


def test_taf_dictionary_contains_common_use_cases() -> None:
    assert TAF_NAMES[1] == "Datensparsamer Tarif"
    assert TAF_NAMES[7] == "Zählerstandsgangmessung"
    assert TAF_NAMES[15] == "Verarbeitung von Messwerten aus registrierenden Messeinrichtungen"


@pytest.mark.parametrize(
    ("number", "expected"), [(1, "Datensparsamer Tarif"), ("7", "Zählerstandsgangmessung")]
)
def test_taf_name_accepts_numbers_and_strings(number: int | str, expected: str) -> None:
    assert taf_name(number) == expected


@pytest.mark.parametrize("number", [None, True, "unknown", 99])
def test_taf_name_returns_none_for_unknown_values(number: object) -> None:
    assert taf_name(number) is None  # type: ignore[arg-type]
