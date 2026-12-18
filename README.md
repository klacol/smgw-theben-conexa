# smgw-theben-conexa

[![PyPI](https://img.shields.io/pypi/v/smgw-theben-conexa)](https://pypi.org/project/smgw-theben-conexa/)
[![CI](https://github.com/klacol/smgw-theben-conexa/actions/workflows/ci.yml/badge.svg)](https://github.com/klacol/smgw-theben-conexa/actions/workflows/ci.yml)

Eigenständige Python-Bibliothek für das **Theben CONEXA 3.0 Smart Meter Gateway** über die
M2M-Schnittstelle **IF_GW_CON**. Sie ist unabhängig vom EnergyManager und von der
Home-Assistant-Integration nutzbar.

> Inoffizielles Community-Projekt – nicht mit Theben oder der Theben AG verbunden.

## Funktionen

- Alle dokumentierten IF_GW_CON-Methoden:
  `smgw-info`, `user-info`, `usage-point-info`, `log`, `readings` und `self-test`
- Typisierte Dataclasses für Antworten und eigene Exception-Hierarchie
- **HTTPS als Standard**, TLS-Mindestversion 1.2 und explizites `scheme="http"` nur auf Wunsch
- **TOFU-Zertifikatspinning**: Das Gateway-Zertifikat wird beim ersten Kontakt geladen, im
  Benutzerprofil gespeichert und danach als Trust Anchor verwendet
- **Theben-Digest-Workaround**: Die Digest-Authentifizierung erzwingt MD5, weil die Firmware
  MD5 und SHA-256 anbietet, aber nur MD5 korrekt akzeptiert
- Korrektes `channels`-Format (`{"obis": "..."}`), UTC-normalisierte Zeitstempel,
  24-Stunden-Default für Readings und lokale Prüfung des 31-Tage-Limits
- `python-dotenv`-Unterstützung für `CONEXA_*`-Variablen
- Python 3.11+ und `py.typed`

## Installation

Mit **uv**:

```bash
uv add smgw-theben-conexa
```

Oder mit pip:

```bash
pip install smgw-theben-conexa
```

## Schnellstart

Für die TLS-Prüfung muss der verwendete Hostname zum Zertifikat passen. Die CONEXA-Geräte
haben in der Regel einen SAN-Namen wie `ethe0300186023.sm`. Diesen Namen verwenden und im
DNS bzw. in der lokalen Hosts-Datei auf die Gateway-IP zeigen lassen.

```python
from smgw_theben_conexa import ConexaClient

with ConexaClient(
    ip_address="ethe0300186023.sm",
    username="ihr-benutzername",
    password="ihr-passwort",
) as client:
    client.connect()  # lädt/pinnt das Zertifikat und validiert per smgw-info

    info = client.gateway_info
    assert info is not None
    print(info.smgw_id, info.firmware_info.version)

    for point in client.get_active_usage_points():
        print(point.usage_point_id, point.taf_number, point.taf_state)

    readings = client.get_readings(
        usage_point_id=client.get_active_usage_points()[0].usage_point_id,
        database="origin",
        last_reading=True,
    )
    for channel in readings:
        for reading in channel.readings:
            print(channel.obis, reading.value, reading.capture_time)
```

`connect()` führt standardmäßig einen ICMP-Ping aus (nur Warnung, kein Abbruch) und ruft
`smgw-info` ab, um Zugangsdaten und Schnittstelle zu validieren. Mit
`connect(check_ping=False, validate=False)` lässt sich nur die Session vorbereiten.

### Zertifikat und TOFU

Beim ersten Kontakt wird das Zertifikat ungeprüft vom Gateway geladen (Trust on First Use)
und anschließend in einem benutzerspezifischen Verzeichnis gespeichert:

- Windows: `%LOCALAPPDATA%\smgw-theben-conexa\`
- macOS: `~/Library/Application Support/smgw-theben-conexa/`
- Linux: `$XDG_STATE_HOME/smgw-theben-conexa/` oder `~/.local/state/smgw-theben-conexa/`

Der Speicherort kann per Umgebungsvariable `SMGW_THEBEN_CONEXA_STATE_DIR` oder Argument
`cert_file=` geändert werden.

Vor der ersten Freigabe den Fingerprint mit den Angaben des Geräts/Netzbetreibers
vergleichen:

```python
client = ConexaClient("ethe0300186023.sm", cert_file="ethe0300186023.pem")
client.download_certificate()
print(client.certificate_fingerprint())
```

Ändert sich das Zertifikat später, schlägt die TLS-Prüfung fehl. Erst nach bewusster Prüfung
des neuen Fingerprints mit `client.download_certificate(force=True)` ersetzen. Für lokale
Tests kann `verify_ssl=False` gesetzt werden – das ist unsicher und erzeugt eine Warnung.
Ein Modul-Import unterdrückt die `InsecureRequestWarning` nicht mehr global.

## Konfiguration über Umgebungsvariablen

```dotenv
CONEXA_IP_ADDRESS=ethe0300186023.sm
CONEXA_PORT=443
CONEXA_USERNAME=ihr-benutzername
CONEXA_PASSWORD=ihr-passwort
# optional:
CONEXA_SCHEME=https
CONEXA_API_PATH=/smgw/m2m/
CONEXA_CERT_FILE=
CONEXA_VERIFY_SSL=true
CONEXA_TIMEOUT=30
```

```python
from smgw_theben_conexa import create_client_from_env

with create_client_from_env() as client:  # lädt .env aus dem Arbeitsverzeichnis
    client.connect()
```

Bestehende Prozessumgebungsvariablen haben Vorrang vor Einträgen in `.env`.

## API im Überblick

| Methode | IF_GW_CON | Beschreibung |
|---|---|---|
| `get_gateway_info()` | A-2.2 | Gateway-ID, Zustand, Firmware, Zertifikate |
| `get_user_info()` | A-2.3 | Alle Tarifanwendungsfälle inkl. Abrechnungsperioden und Zählern |
| `get_active_usage_points()` | A-2.3 | Laufende Tarife, TAF 7 zuerst |
| `get_usage_point_info(id, database=None)` | A-2.4 | TAF-Profil, Transparenz-Bit, Kanäle |
| `get_log(fromtime=..., totime=..., fromindex=..., count=...)` | A-2.5 | Logbuch mit validierten Parameterkombinationen |
| `get_readings(usage_point_id, database, channels=None, last_reading=False, fromtime=None, totime=None)` | A-2.6 | Messwerte, standardmäßig die letzten 24 Stunden |
| `trigger_self_test()` | A-2.7 | Selbsttest auslösen (max. einmal pro 10 Minuten) |

Nützliche Enums und Helfer:

- `DatabaseType`: `ORIGIN`, `DERIVED`, `CALCULATED`, `DAILY`
- `select_active_usage_points(points)`: laufende Tarife, TAF 7 bevorzugt
- `LogLevel`: `INFORMATIONAL`, `WARNING`, `ERROR`, `ALERT`

### Readings

- `channels` wird als Liste von OBIS-Codes übergeben:
  `channels=["0100010800ff", "0100020800ff"]`.
- Bei `last_reading=False` sind `fromtime` und `totime` optional. Werden beide weggelassen,
  fragt die Bibliothek die letzten 24 Stunden in UTC ab. Ein einzelner Zeitwert oder ein
  Zeitraum über 31 Tage wird lokal abgelehnt.
- Zeitangaben können ISO-8601-Strings oder `datetime`-Objekte sein; naive Werte gelten als UTC.
- `database` akzeptiert `DatabaseType` oder den passenden String, z. B. `"origin"`.

### Log

Nur die in IF_GW_CON A-2.5 erlaubten Kombinationen werden an das Gateway gesendet:
`fromtime`, `totime`, `fromtime+totime`, `fromindex`, `count`, `fromindex+count`,
`fromtime+count`, `fromtime+totime+count` sowie keine Parameter. `count` wird auf 1500
begrenzt.

## Fehlerbehandlung

```python
from smgw_theben_conexa import (
    ConexaAPIError,
    ConexaAuthenticationError,
    ConexaClientError,
    ConexaNetworkError,
    ConexaProtocolError,
)

try:
    with ConexaClient("ethe0300186023.sm", username="user", password="secret") as client:
        client.connect()
        info = client.get_gateway_info()
except ConexaAuthenticationError as error:
    print("Zugangsdaten abgelehnt:", error.status_code)
except ConexaProtocolError as error:
    print("Gateway antwortet nicht wie in IF_GW_CON erwartet:", error)
except ConexaAPIError as error:
    print("Gateway-Fehler:", error.status_code, error.response_body)
except ConexaNetworkError as error:
    print("Netzwerk-/TLS-Problem:", error)
```

`ConexaAuthenticationError` ist eine Unterklasse von `ConexaAPIError`. HTTP 401 wird als
Authentifizierungsfehler, ungültiges JSON oder eine falsche Struktur als
`ConexaProtocolError` und Transport-/TLS-Fehler als `ConexaNetworkError` gemeldet.

## Kompatibilität

Der frühere Importweg bleibt als Shim installiert:

```python
from conexa_client import ConexaClient  # funktioniert weiterhin
```

### Änderungen in 2.0.0

- Das Protokoll wird nicht mehr aus dem Port abgeleitet. Standard ist HTTPS; `scheme="http"`
  muss ausdrücklich gesetzt werden.
- `connect()` validiert standardmäßig per `smgw-info` (abschaltbar mit `validate=False`).
- Theben-MD5-Workaround für Digest Auth; TLS-Mindestversion 1.2.
- `channels` verwendet das vom Gerät erwartete `obis`-Feld.
- Standard-Timeout 30 statt 10 Sekunden.
- Fehlerklassen werden korrekt zugeordnet; ungültige Antworten schlagen laut fehl.
- Zertifikatspins liegen im Benutzerprofil statt im aktuellen Arbeitsverzeichnis.
- Alte Prototyp-Skripte wurden nach `legacy/` verschoben und sind nicht Teil des Pakets.

Die vollständige Historie steht in [CHANGELOG.md](CHANGELOG.md).

## Entwicklung mit uv

```bash
uv sync --dev
uv run pytest
uv run pytest --cov=smgw_theben_conexa --cov-report=term-missing
uv run ruff check .
uv run ruff format --check .
uv build
uv run twine check dist/*
```

Die Tests laufen vollständig offline. HTTP-, Redirect-, Digest- und TLS-Szenarien werden
gegen lokale Testserver mit eigenen Testzertifikaten geprüft; es werden keine echten
Zählerdaten und keine Zugangsdaten benötigt.

### Veröffentlichen

Die Veröffentlichung läuft wie beim `clage_homeserver` über GitHub Actions und
`pypa/gh-action-pypi-publish`.

1. Einmalig im GitHub-Repository unter **Settings → Secrets and variables → Actions** das
   Secret `PYPI_API_TOKEN` mit einem PyPI-API-Token für dieses Projekt anlegen.
2. Die Änderungen nach `main` pushen.
3. In GitHub einen **Release** veröffentlichen (z. B. Tag `v2.0.0`). Erst dieses Event startet
   [publish-to-pypi.yml](.github/workflows/publish-to-pypi.yml), baut Wheel und Sdist mit uv
   und lädt sie zu PyPI hoch.

Für einen Vorabtest gibt es [publish-to-test-pypi.yml](.github/workflows/publish-to-test-pypi.yml):
Es reagiert auf Pushs in den Branch `dev` oder kann manuell per **workflow_dispatch** gestartet
werden und benötigt das Secret `TEST_PYPI_API_TOKEN`. TestPyPI-Pakete werden mit
`--index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/`
installiert.

Lokal prüfen, ohne zu veröffentlichen:

```bash
uv build --sdist --wheel --out-dir dist/
uv run twine check dist/*
```

Ein manueller Upload ist alternativ mit `uv publish` und eigenem API-Token möglich:

```bash
uv publish --token "$UV_PUBLISH_TOKEN"
```

## Dokumentation und Herkunft

- [Schnittstellenbeschreibung IF_GW_CON](Docs/Schnittstellenbeschreibung_IF_GW_CON.md)
- Die Bibliothek führt Erkenntnisse aus frühen Python-Prototypen, der Home-Assistant-Theben-
  Integration und dem nicht öffentlichen EnergyManager-C#-Client zusammen.
- Die alten Lern- und Debug-Skripte liegen in `legacy/` und dokumentieren die Entwicklung mit
  `requests`, `httpx` und den Redirect-/SAN-Untersuchungen. Sie sind nicht für den produktiven
  Einsatz gedacht.

## Lizenz

MIT – siehe [LICENSE](LICENSE).
