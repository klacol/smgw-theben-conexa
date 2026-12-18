# Changelog

Alle wesentlichen Änderungen dieses Projekts werden hier festgehalten.
Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
die Versionierung folgt [Semantic Versioning](https://semver.org/lang/de/).

## [2.0.0] – 2026-12-18

Erste eigenständig paketierte Version der Bibliothek. Sie führt die
Theben-Erkenntnisse aus den frühen Python-Prototypen, der Home-Assistant-Integration
und dem EnergyManager-C#-Client zusammen.

### Added

- Installierbares Paket `smgw-theben-conexa` mit Importname `smgw_theben_conexa`
- `pyproject.toml`, `uv.lock`, `.python-version`, `py.typed` und MIT-Lizenz
- Typisierte Exception `ConexaProtocolError`
- `get_active_usage_points()` und `select_active_usage_points()` (TAF 7 bevorzugt)
- Umfangreiche Offline-Test-Suite inkl. lokaler HTTP-, Redirect-, Digest- und
  TLS-/TOFU-Testserver

### Changed

- HTTPS ist Standard und wird nicht mehr aus dem Port abgeleitet; `scheme="http"`
  muss ausdrücklich angegeben werden
- TLS-Mindestversion 1.2; eigenes SSL-Context-Handling über einen `HTTPAdapter`
- Digest-Authentifizierung erzwingt MD5 für CONEXA-Firmware, die zwar SHA-256
  anbietet, aber nur MD5 akzeptiert
- `connect()` prüft standardmäßig per `smgw-info` (`validate=False` schaltet das ab)
- Standard-Timeout beträgt 30 Sekunden
- `get_readings()` sendet `channels` als `[{"obis": "..."}]`
- Bei `last_reading=False` sind Zeitraumgrenzen optional; ohne Angaben werden die
  letzten 24 Stunden abgefragt. Der 31-Tage-Grenzwert wird lokal geprüft
- Zeitangaben werden nach UTC normalisiert; `datetime` wird akzeptiert
- Log-Parameterkombinationen werden lokal nach IF_GW_CON A-2.5 validiert
- HTTP 401 wird als `ConexaAuthenticationError` gemeldet
- Zertifikatspins werden im Benutzerprofil statt im Arbeitsverzeichnis abgelegt
- Der alte Import `from conexa_client import ...` bleibt als Shim erhalten

### Fixed

- Ungültige JSON-Antworten werden als Protokollfehler statt als Netzwerkfehler gemeldet
- Fehlende Pflichtstrukturen in Antworten werden nicht mehr still als leere Objekte
  interpretiert
- Der frühere Widerspruch zwischen automatischem `.env`-Laden und der Umsetzung ist
  behoben; geladen wird die `.env` des Arbeitsverzeichnisses
- Globale Unterdrückung der `InsecureRequestWarning` entfernt
- Veraltete `requirements.txt`-Abhängigkeiten durch `pyproject.toml`/`uv.lock` ersetzt
- Eingecheckte `__pycache__`-Datei entfernt

## [1.0.0] – historisch

Die vorherige, nicht als Paket veröffentlichte Sammlung von Prototypen
(`conexa_client.py`, `theben-conexa-requests.py`, `theben-conexa-httpx.py`) liegt
teilweise in `legacy/` zur Nachvollziehbarkeit.
