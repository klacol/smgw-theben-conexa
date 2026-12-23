# Changelog

Alle wesentlichen Änderungen dieses Projekts werden hier festgehalten.
Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
die Versionierung folgt [Semantic Versioning](https://semver.org/lang/de/).

## Unreleased

### Added

- `hello-conexa`: CLI-Optionen für Datenbank, TAF-Auswahl, Historie und Zeitraum,
  OBIS-Filter, Rohwerte, Logbuch, Selbsttest und ausblendbares Zeitprofil
- Programmatische Factories `create_client(...)` und `create_clients(...)` für
  explizite Verbindungsparameter und mehrere Zugangsdatensätze ohne `.env`
- `discover_gateway(clients)` zum Ermitteln der benutzerspezifisch sichtbaren Usage
  Points, Zähler und OBIS-Kanäle inklusive Fehlerbericht pro Konto und Usage Point;
  `hello-conexa --discover` gibt die Discovery direkt in der Konsole aus und zeigt
  Medium, kanonischen OBIS-Code, Bezeichnung und den letzten Origin-Wert in Anzeigeeinheit.
  `DiscoveredChannel` liefert alle Anzeigedaten fertig aufgelöst im Discovery-Ergebnis.
- `TAF_NAMES`/`taf_name()` für die BSI-Bezeichnungen der Tarifanwendungsfälle;
  die Discovery-Tabelle zeigt die TAF-Bezeichnung mit an

### Changed

- OBIS-Parsing, Medienklassifikation, Katalog und DLMS-Skalierung auf die externe
  Bibliothek `obis-parser>=0.1.0` umgestellt; die eigenen Module `obis.py`,
  `obis_catalog.py` und `measurement.py` sowie deren alte Hilfsexporte wurden entfernt.
  OBIS-Codes werden jetzt über `obis_parser.OBIS` aufgelöst; `scale_reading()`,
  `display_unit_name()` und `dlms_unit_name()` bleiben als dünne Adapter erhalten.
  Anzeigenamen und Medienklassifikation folgen den `obis-parser`-Konventionen; die
  eigenen deutschen Namens- und Medium-Labeltabellen entfallen.
- Mindestanforderung auf Python 3.13 angehoben; Python 3.11 und 3.12 werden nicht
  mehr unterstützt

## [0.2.0] – 2026-12-18

Erste eigenständig paketierte Version der Bibliothek. Sie führt die
Theben-Erkenntnisse aus den frühen Python-Prototypen, der Home-Assistant-Integration
und einem internen C#-Client zusammen.

### Added

- Installierbares Paket `smgw-theben-conexa` mit Importname `smgw_theben_conexa`
- `pyproject.toml`, `uv.lock`, `.python-version`, `py.typed` und MIT-Lizenz
- Typisierte Exception `ConexaProtocolError`
- `get_active_usage_points()` und `select_active_usage_points()` (TAF 7 bevorzugt)
- `get_preferred_usage_points()`, `get_meter_ids()`, `group_usage_points_by_meter()` und
  `select_preferred_usage_points()` für Multi-Zähler- und Tarifmodelle
- `UsagePointInfo.channels()` für dynamische, typisierte OBIS-Kanäle mit Scaler/Einheit
- `server_hostname` und `CONEXA_SERVER_HOSTNAME`: TLS-Prüfung gegen den SAN-Namen bei
  Verbindung über eine IP-Adresse
- Automatische Ableitung des TLS-Server-Namens aus dem Zertifikat bei IP-Verbindungen mit
  genau einem DNS-SAN; expliziter Override bleibt verfügbar
- Erstkontakt mit leerem TOFU-Verzeichnis funktioniert nur mit der IP: Zertifikat laden,
  SAN bestimmen, danach Snapshot/API-Aufruf gegen den SAN validieren
- `create_clients_from_env()` und nummerierte Zugangsdatenpaare
  (`CONEXA_USERNAME1`/`CONEXA_PASSWORD1`, ...), z. B. für getrennte Bezugs-/Einspeisungskonten
- Optionaler `AsyncConexaClient` auf Basis von `httpx.AsyncClient` (Extra `[httpx]`) mit
  eigenem `ThebenHttpxDigestAuth`-MD5-Workaround, `create_async_clients_from_env()` und
  gemeinsamer Parser-/Validierungslogik mit dem synchronen Client
- OBIS-Helfer `obis_to_bytes()`, `obis_from_bytes()`, `parse_obis_code()` und
  `ObisCodeParts`
- Medium-/OBIS-Katalog `Medium`, `EnergyDirection`, `ObisCodeType`,
  `OBIS_CODE_DEFINITIONS` und `lookup_obis_code()`
- `scale_reading()`, `display_unit_name()`, `dlms_unit_name()` und `Reading.scaled_value()`
  für exakte Decimal-Skalierung und VDE-AR-E-2418-6/TRuDI-Einheiten
- `HelloConexa`-Konsolenclient (`hello-conexa`) mit Rich-Tabellen, TAF-7-Bevorzugung,
  Kontenzusammenführung und deutscher Zahlenformatierung
- OBIS-Parser akzeptiert COSEM-Logical-Names mit Zählersuffix
  (`0100010800ff.<meter>.sm`)
- Zeitmessung je API-Aufruf mit `RequestTiming`, `TimingSummary`, `client.timings` und
  `client.timing_summary`: summiert HTTP-/Gateway-Wartezeit inklusive Redirect- und
  Digest-Runden und trennt sie von der Client-Verarbeitungszeit
- `HelloConexa` zeigt ein Zeitprofil je Methode und den Gateway-/Client-Anteil an
- Arbeitsdokument [Requests und Antworten](Docs/Requests-und-Antworten.md) mit
  JSON-Request-/Response-Beispielen, Zeitraumregeln und dem COSEM-/XML-Pfad
- Optionaler VDE-AR-E-2418-6-Export (`build_vde_usage_points`, `render_vde_xml`,
  `to_vde_xml`) aus den vorhandenen Gateway-Modellen; aus dem TRuDI-XSD generierte
  Python-Klassen und XSD-validierte Tests
- Integrierter VDE-Abzug (`fetch_vde_usage_points`, `fetch_vde_xml`) inklusive
  automatischer Historienfenster und optionalem Log-Abruf
- `iter_time_windows`, `iter_readings`, `collect_readings` und `ReadingChunk` für
  sequenzielle Readings über das 31-Tage-Limit hinaus
- Herkunfts- und Lizenzhinweise in den kopierten XSD-Dateien und generierten
  VDE-Modellen
- Umfangreiche Offline-Test-Suite inkl. lokaler HTTP-, Redirect-, Digest- und
  TLS-/TOFU-Testserver

### Changed

- Python-Paket und `conexa_client`-Shim in das `src/`-Layout verschoben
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
- Nicht beschreibbarer Standard-TOFU-Ordner fällt auf `.smgw-theben-conexa/` im
  Arbeitsverzeichnis und danach auf das temporäre Verzeichnis zurück
- Synchroner Client merkt sich nach dem ersten erfolgreichen Redirect die
  benutzerspezifische Ziel-URL und vermeidet den erneuten `307`-Roundtrip bei jedem
  weiteren API-Aufruf; `HelloConexa` ruft `smgw-info` nur noch für das erste Konto ab

### Fixed

- Ping-Erreichbarkeit verlangt zusätzlich zum Exit-Code 0 eine echte Echo-Antwort mit
  TTL-Wert; Windows meldet `Destination Host Unreachable` teils ebenfalls mit Code 0
  (Issue #2)
- Ungültige JSON-Antworten werden als Protokollfehler statt als Netzwerkfehler gemeldet
- Fehlende Pflichtstrukturen in Antworten werden nicht mehr still als leere Objekte
  interpretiert
- Usage Points werden nicht mit Zählern gleichgesetzt; OBIS-Codes bleiben generisch
- Der frühere Widerspruch zwischen automatischem `.env`-Laden und der Umsetzung ist
  behoben; geladen wird die `.env` des Arbeitsverzeichnisses
- Globale Unterdrückung der `InsecureRequestWarning` entfernt
- Veraltete `requirements.txt`-Abhängigkeiten durch `pyproject.toml`/`uv.lock` ersetzt
- Eingecheckte `__pycache__`-Datei entfernt

### Removed

- `legacy/`: frühere Prototyp- und Debug-Skripte entfernt

## [1.0.0] – historische Vorversion, nicht veröffentlicht

Die vorherige, nicht als Paket veröffentlichte Sammlung von Prototypen
(`conexa_client.py`, `theben-conexa-requests.py`, `theben-conexa-httpx.py`) ist
nicht mehr Bestandteil des Repositories; die Erkenntnisse daraus sind in
Bibliothek und Tests eingeflossen.
