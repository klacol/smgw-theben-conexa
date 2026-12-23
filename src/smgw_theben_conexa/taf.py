"""Names for German smart-meter-gateway tariff use cases (TAF)."""

from __future__ import annotations

from types import MappingProxyType

#: Tarifanwendungsfälle nach BSI TR-03109-1. Not every gateway supports every TAF;
#: TAF 3-5, 11-13 and 16 are historical or supplementary definitions.
TAF_NAMES: MappingProxyType[int, str] = MappingProxyType(
    {
        1: "Datensparsamer Tarif",
        2: "Zeitvariabler Tarif",
        3: "Lastvariable Tarife",
        4: "Verbrauchsvariable Tarife",
        5: "Ereignisbasierte Tarifierung",
        6: "Abruf von Messwerten im Bedarfsfall",
        7: "Zählerstandsgangmessung",
        8: "Lastgangbildung mit Maximalwerten",
        9: "Abruf der Ist-Einspeisung",
        10: "Abruf von Netzzustandsdaten",
        11: "Steuerung von unterbrechbaren Verbrauchseinrichtungen und Erzeugungsanlagen",
        12: "Prepaid-Tarif",
        13: "Bereitstellung von Messwertsätzen zur Visualisierung für den Letztverbraucher",
        14: "Hochfrequente Messwertbereitstellung für Mehrwertdienste",
        15: "Verarbeitung von Messwerten aus registrierenden Messeinrichtungen",
        16: "Ereignisbasierte Zählerstandserfassung",
    }
)


def taf_name(number: int | str | None) -> str | None:
    """Return the BSI name for a TAF number, or ``None`` if it is unknown."""

    if number is None or isinstance(number, bool):
        return None
    try:
        numeric = int(number)
    except (TypeError, ValueError):
        return None
    return TAF_NAMES.get(numeric)


__all__ = ["TAF_NAMES", "taf_name"]
