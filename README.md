# smgw-theben-conexa

[![PyPI](https://img.shields.io/pypi/v/smgw-theben-conexa)](https://pypi.org/project/smgw-theben-conexa/)
[![CI](https://github.com/klacol/smgw-theben-conexa/actions/workflows/ci.yml/badge.svg)](https://github.com/klacol/smgw-theben-conexa/actions/workflows/ci.yml)

Eigenständige Python-Bibliothek für das **Theben CONEXA 3.0 Smart Meter Gateway** über die M2M-Schnittstelle **IF_GW_CON**. Sie ist unabhängig nutzbar.

> Inoffizielles Community-Projekt – nicht mit Theben oder der Theben AG verbunden.

## Funktionen

- Alle dokumentierten IF_GW_CON-Methoden: `smgw-info`, `user-info`, `usage-point-info`, `log`, `readings` und `self-test`
- Typisierte Dataclasses für Antworten und eigene Exception-Hierarchie
- **HTTPS als Standard**, TLS-Mindestversion 1.2 und explizites `scheme="http"` nur auf Wunsch
- **TOFU-Zertifikatspinning**: Das Gateway-Zertifikat wird beim ersten Kontakt geladen, im Benutzerprofil gespeichert und danach als Trust Anchor verwendet
- **Theben-Digest-Workaround**: Die Digest-Authentifizierung erzwingt MD5, weil die Firmware MD5 und SHA-256 anbietet, aber nur MD5 korrekt akzeptiert
- Korrektes `channels`-Format (`{"obis": "..."}`), UTC-normalisierte Zeitstempel, 24-Stunden-Default für Readings und lokale Prüfung des 31-Tage-Limits
- `python-dotenv`-Unterstützung für `CONEXA_*`-Variablen
- Optionaler **Async-Client auf Basis von httpx** für asyncio und Home-Assistant-Anwendungen
- OBIS-Parsing, Medienklassifikation, Katalog und DLMS-Skalierung über `obis-parser>=0.1.0`
- Programmatische `create_client(...)`- und `create_clients(...)`-Factories unabhängig von `.env`
- **HelloConexa**-Konsolenclient mit Rich-Tabellen, Scaler-Umrechnung und Einheitenanzeige
- Unterstützung für 1:n Szenarien, d.h. am SMGW können beliebig viele Zähler angeschlossen werden, deren Daten über das SNFG abgefragt werden können. Jeder Zähler kann beliebig viele OBIS Codes ausliefern.h
- Python 3.13+ und `py.typed`

## Installation

Mit **uv**:

```bash
uv add smgw-theben-conexa
```

Oder mit pip:

```bash
pip install smgw-theben-conexa
```

Für den asynchronen httpx-Client (optional):

```bash
uv add "smgw-theben-conexa[httpx]"
# oder
pip install "smgw-theben-conexa[httpx]"
```

Für den VDE-AR-E-2418-6-Export (optional):

```bash
uv add "smgw-theben-conexa[vde]"
# oder
pip install "smgw-theben-conexa[vde]"
```

## HelloConexa

### Ersteinrichtung

Vor dem ersten Aufruf im Repository die Vorlage kopieren und mindestens die Gateway-IP-Adresse sowie ein Benutzer/Passwort-Paar eintragen:

```powershell
Copy-Item .env.example .env
```

Unter macOS/Linux entsprechend:

```bash
cp .env.example .env
```

Danach die `.env` öffnen und mindestens diese drei Werte ausfüllen:

```dotenv
CONEXA_IP_ADDRESS=192.0.2.10
CONEXA_USERNAME1=benutzer1
CONEXA_PASSWORD1=passwort1
CONEXA_USERNAME2=benutzer2
CONEXA_PASSWORD2=passwort2
CONEXA_USERNAME3=benutzer3
CONEXA_PASSWORD3=passwort3
```

`CONEXA_PORT=443` kann unverändert bleiben. Ein zweiter Zugangsdatensatz ist optional: `CONEXA_USERNAME2` und `CONEXA_PASSWORD2` nur ausfüllen, wenn ein weiteres Konto abgefragt werden soll – zum Beispiel ein separater Benutzer für die Einspeisung, der zusätzliche Kanäle wie die Einspeiseenergie freigibt. Die `.env` wird aus dem aktuellen Arbeitsverzeichnis geladen, ist in `.gitignore` eingetragen und sollte nicht eingecheckt werden.

### Kein DHCP vom Messstellenbetreiber?

Manche Messstellenbetreiber aktivieren leider für den HAN-Port kein DHCP, sondern konfigurieren es mit einer statischen IP-Adresse. Das BSI empfiehlt zwar DHCP, aber das wird manchmal nicht umgesetzt. Dann ist das Gateway über die übliche automatische Netzwerkkonfiguration (z.B. über die Fritzbox) nicht auffindbar, obwohl die HTTPS-Schnittstelle weiterhin funktioniert. Als Workaround kann ein eigener Router ein separates Netz aufspannen und über NAT erreichbar machen; bei uns läuft dafür ein GL.iNet-Reiserouter (z. B. GL-iNet MT300N-V2).

Der GL.iNet ist dabei **nicht Teil des normalen Haus-LANs**, sondern verbindet zwei getrennte Netze. Die Begriffe LAN und WAN beziehen sich auf seine Ports. Wenn der Messstellenbetreiber z.B. die IP-Adresse 10.11.120.2 vergeben hat, dass ist die Konfiguration so:

```text
Fritzbox-LAN (Dein Hausnetz, z.B. 192.168.0.0/24)
  └── WAN-Port des GL.iNet
        ├── Admin-Oberfläche: 192.168.0.119 (freie IP in Deinem Hausnetz festlegen)
        ├── NAT-IP des SMGW: 192.168.0.120 (freie IP in Deinem Hausnetz festlegen)
        └── LAN-Port des GL.iNet: eigenes SMGW-Netz z.B. 10.11.120.0/24 (Netz für die statischer IP des MSB)
              ├── GL.iNet-LAN 10.11.120.1
              └── SMGW 10.11.120.2 (statische IP des MSB)
```

Der WAN-Port steckt also im Fritzbox-LAN, während das SMGW direkt am LAN-Port des Reiserouters hängt. Dieses LAN ist ein eigenes, vom Haus-LAN getrenntes Netz.

Für diese Router-Konfiguration müssen DNAT- und SNAT-Regeln eingerichtet werden, damit Anfragen aus dem Clientnetz korrekt in das SMGW-Netz und zurück übersetzt werden. Das Gateway darf außerdem keine Route ins Internet erhalten – sonst antwortet das SMGW nicht. Das SMGW-Netz muss daher vom Internet-Routing getrennt bleiben.

### Aufruf

`HelloConexa` liest alle konfigurierten Zugangsdaten nacheinander aus (keine parallelen Anfragen), wählt pro Zähler den bevorzugten TAF, skaliert die Rohwerte mit `Decimal` und zeigt die letzten Messwerte gruppiert nach Zähler in der Konsole an. Standardmäßig werden nur lesende Endpunkte aufgerufen; mit `--self-test` kann zusätzlich der Gateway-Selbsttest ausgelöst werden.

```bash
# im Repository mit den Entwicklungsabhängigkeiten
uv run hello-conexa
# oder direkt über das Skript
uv run python hello_conexa.py

# als installiertes Paket mit dem optionalen Extra
uv pip install "smgw-theben-conexa[hello]"
hello-conexa
```

Mit Parametern lassen sich Datenbank, Tarife, Zeitraum, Kanäle und Ausgabe steuern:

```bash
# alle aktiven Tarife statt nur den bevorzugten je Zähler
uv run hello-conexa --all-taf
# nur aktive TAF 1 und 7
uv run hello-conexa --taf 1 --taf 7
# Historie der letzten 24 Stunden, nur Wirkenergie Bezug
uv run hello-conexa --history --obis 1.8.0
# eigener Zeitraum; mehr als 31 Tage werden automatisch in zulässige Fenster zerlegt
uv run hello-conexa --from 2026-01-01T00:00:00Z --to 2026-03-01T00:00:00Z --obis 1.8.0
# abgeleitete Datenbank und TAF 2
uv run hello-conexa --database calculated --taf 2 --history
# Rohwerte, letzte 20 Logbucheinträge und ohne Zeitprofil
uv run hello-conexa --raw --log 20 --no-timings
# Gateway-Selbsttest auslösen (höchstens einmal pro 10 Minuten)
uv run hello-conexa --self-test
```

| Option | Wirkung |
| --- | --- |
| `--database NAME` | Datenbank `origin`, `derived`, `calculated` oder `daily` (Standard: `origin`) |
| `--all-taf` | alle aktiven Tarifanwendungsfälle statt nur den bevorzugten je Zähler lesen |
| `--taf TAF` | auf aktive Usage Points mit dieser TAF-Nummer einschränken; mehrfach angebbar |
| `--history` | alle Messwerte statt nur den letzten Wert lesen; ohne Zeitraum die letzten 24 Stunden |
| `--from ISO-ZEIT`, `--to ISO-ZEIT` | eigenen historischen Zeitraum setzen; beide Angaben erforderlich |
| `--obis OBIS ...` | auf OBIS-Codes in Kurz-, Voll- oder Hexform filtern; mehrere möglich |
| `--raw` | Rohwerte ohne Scaler- und Einheitenumrechnung anzeigen |
| `--log [N]` | die letzten `N` Logbucheinträge anzeigen (ohne `N`: 20) |
| `--self-test` | Gateway-Selbsttest auslösen; schreibt ins Log und ist kein rein lesender Aufruf |
| `--no-timings` | das Zeitprofil am Ende nicht anzeigen |
| `--discover` | nur sichtbare Usage Points, Zähler und OBIS-Kanäle je Konto anzeigen |

Die Ausgabe enthält Gateway-ID, Firmware, Zähler, verbundene Konten und je Messwert: OBIS-Kurz- und Hexform, Klartextname aus dem OBIS-Katalog, skalierten Wert mit Einheit, Erfassungszeit, TAF und die beteiligten Konten. Bekannte Energieeinheiten werden von
Wh/VAh/varh in kWh/kVAh/kvarh umgerechnet (z. B. Rohwert `12345678`, Scaler `-1`, Einheitencode `30` → `1.234,5678 kWh`). Fehler eines Kontos werden gesammelt angezeigt, die übrigen Konten laufen weiter.

Der erste Request folgt dem `307`-Redirect vom `/smgw/m2m/`-Einstieg zur benutzerspezifischen URL; weitere Aufrufe desselben Clients gehen direkt dorthin. So entfällt der Redirect-Aufwand pro Messwertabruf. `HelloConexa` holt `smgw-info` außerdem nur für das erste verbundene Konto; weitere Konten validieren sich über ihren ersten Datenabruf.

Am Ende zeigt `HelloConexa` ein **Zeitprofil** je Methode sowie die Gesamtaufteilung `Gateway/Netz` gegenüber `Client`. Die Gateway-Zeit umfasst alle tatsächlichen HTTP-Runden einschließlich TLS, Redirects und Digest-Wiederholungen; die Client-Zeit ist der verbleibende Anteil für Aufbereitung, Digest-Berechnung, Parsing und Setup.

Die Theben CONEXA 3.0 antwortet sehr langsam: In unseren Messungen werden rund 95 % der Abfragezeit durch das Gerät verursacht, nur ein kleiner Rest entfällt auf den Client. Eine Live-Abfrage – etwa der aktuellen Wirkleistung als Messung der Einspeiseleistung zur Steuerung eines Wechselrichters – ist mit dem derzeitigen Setting über den HAN-Port deshalb nicht praktikabel. Die Bibliothek eignet sich
eher für Momentaufnahmen und periodische Abfragen als für eine verzögerungsfreie Live-Anzeige oder Regelung.

## Schnellstart

Für die TLS-Prüfung muss der verwendete Hostname zum Zertifikat passen. Die CONEXA-Geräte haben in der Regel einen SAN-Namen wie `ethe0300186023.sm`. Dieser kann als Hostname verwendet und per DNS/Hosts auf die Gateway-IP gezeigt werden. Alternativ genügt die Gateway-IP: Bei einer einzelnen DNS-SAN liest die Bibliothek den Namen aus dem gepinnten Zertifikat und verwendet ihn automatisch für SNI und Hostnamenprüfung.

```python
from smgw_theben_conexa import create_client

with create_client(
    ip_address="ethe0300186023.sm",
    username="ihr-benutzername",
    password="ihr-passwort",
) as client:
    client.connect()  # lädt/pinnt das Zertifikat und validiert per smgw-info

    info = client.gateway_info
    assert info is not None
    print(info.smgw_id, info.firmware_info.version)

    for point in client.get_preferred_usage_points():
        print(point.usage_point_id, point.taf_number, point.taf_state)

    readings = client.get_readings(
        usage_point_id=client.get_preferred_usage_points()[0].usage_point_id,
        database="origin",
        last_reading=True,
    )
    for channel in readings:
        for reading in channel.readings:
            print(channel.obis, reading.value, reading.capture_time)
```

`connect()` führt standardmäßig einen ICMP-Ping aus (nur Warnung, kein Abbruch) und ruft `smgw-info` ab, um Zugangsdaten und Schnittstelle zu validieren. Mit `connect(check_ping=False, validate=False)` lässt sich nur die Session vorbereiten. Ein Exit-Code 0 des Ping-Befehls allein gilt nicht als erreichbar: Die Prüfung verlangt zusätzlich eine echte Echo-Antwort mit TTL-Wert, weil Windows auch bei `Destination Host Unreachable` teils Code 0 liefert.

### Clients programmatisch erstellen

`create_client(...)` nimmt alle Verbindungsparameter direkt entgegen und liest weder
`.env` noch Prozessumgebungsvariablen. Für mehrere Zugangsdatensätze desselben Gateways
– etwa getrennt für Bezug und Einspeisung – gibt es `create_clients(...)`:

```python
from smgw_theben_conexa import create_clients

clients = create_clients(
    ip_address="ethe0300186023.sm",
    credentials=[
        ("benutzer-bezug", "passwort-bezug"),
        ("benutzer-einspeisung", "passwort-einspeisung"),
    ],
)
```

Beide Funktionen akzeptieren die übrigen Verbindungseinstellungen wie `port`,
`scheme`, `server_hostname`, `cert_file`, `verify_ssl`, `timeout` und `api_path` als
Argumente. Ohne `credentials` liefert `create_clients()` einen einzelnen Client ohne
Authentifizierung.

### Verbindung über eine IP-Adresse

Wenn das Gateway nur per IP erreichbar ist und der SAN-Name nicht im DNS/Hosts steht, kann die TCP-Verbindung zur IP aufgebaut und das Zertifikat trotzdem gegen den SAN-Namen geprüft werden. Bei genau einem DNS-SAN geschieht das automatisch:

```python
client = create_client(
    ip_address="192.0.2.10",  # SAN ethe0300186023.sm wird aus dem Pin gelesen
    username="ihr-benutzername",
    password="ihr-passwort",
)
```

Ein expliziter Wert ist nur nötig, wenn das Zertifikat mehrere DNS-SANs enthält (dann wird bewusst kein Name geraten) oder wenn ein bestimmter Name erzwungen werden soll:

```python
client = create_client(
    ip_address="192.0.2.10",
    server_hostname="ethe0300186023.sm",  # DNS-Name aus dem Zertifikat (SAN)
    username="ihr-benutzername",
    password="ihr-passwort",
)
```

`server_hostname` wird als SNI gesendet und für die Hostnamenprüfung des Zertifikats verwendet. Eine DNS-Auflösung des SAN-Namens ist dafür nicht nötig – und im Heimnetz häufig auch nicht vorhanden. Der Name stammt aus dem gepinnten Zertifikat, nicht aus PTR-/A-Records. Das gilt auch für den allerersten Kontakt mit leerem TOFU-Verzeichnis: Die Bibliothek lädt das Zertifikat zunächst per IP, liest daraus den SAN und verwendet ihn für die eigentliche API-Verbindung.

### Zertifikat und TOFU

Beim ersten Kontakt wird das Zertifikat ungeprüft vom Gateway geladen (Trust on First Use) und anschließend in einem benutzerspezifischen Verzeichnis gespeichert:

- Windows: `%LOCALAPPDATA%\smgw-theben-conexa\`
- macOS: `~/Library/Application Support/smgw-theben-conexa/`
- Linux: `$XDG_STATE_HOME/smgw-theben-conexa/` oder `~/.local/state/smgw-theben-conexa/`

Der Speicherort kann per Umgebungsvariable `SMGW_THEBEN_CONEXA_STATE_DIR` oder Argument `cert_file=` geändert werden.

Ist der plattformspezifische Standardordner für den laufenden Python-Prozess nicht beschreibbar, probiert die Bibliothek automatisch `.smgw-theben-conexa/` im aktuellen Arbeitsverzeichnis und danach das temporäre Verzeichnis. Ein explizit gesetzter `SMGW_THEBEN_CONEXA_STATE_DIR` wird nicht ersetzt; dort muss Schreibzugriff bestehen.

Vor der ersten Freigabe den Fingerprint mit den Angaben des Geräts/Netzbetreibers vergleichen:

```python
from smgw_theben_conexa import create_client

client = create_client("ethe0300186023.sm", cert_file="ethe0300186023.pem")
client.download_certificate()
print(client.certificate_fingerprint())
```

Ändert sich das Zertifikat später, schlägt die TLS-Prüfung fehl. Erst nach bewusster Prüfung des neuen Fingerprints mit `client.download_certificate(force=True)` ersetzen. Für lokale Tests kann `verify_ssl=False` gesetzt werden – das ist unsicher und erzeugt eine Warnung. Ein Modul-Import unterdrückt die `InsecureRequestWarning` nicht mehr global.

## Async mit httpx

Für Home Assistant und andere asyncio-Anwendungen gibt es einen optionalen Async-Client mit demselben API-Umfang. Er verwendet `httpx.AsyncClient` und erzwingt über `ThebenHttpxDigestAuth` ebenfalls MD5 – unabhängig davon, welche Digest-Challenge das Gateway zuerst anbietet.

```python
import asyncio

from smgw_theben_conexa import AsyncConexaClient


async def main() -> None:
    async with AsyncConexaClient(
        ip_address="192.0.2.10",
        server_hostname="ethe0300186023.sm",
        username="ihr-benutzername",
        password="ihr-passwort",
    ) as client:
        await client.connect()
        points = await client.get_preferred_usage_points()
        readings = await client.get_readings(points[0].usage_point_id, "origin", last_reading=True)
        print(readings[0].readings[0].value)


asyncio.run(main())
```

`await`-Methoden: `connect`, `get_gateway_info`, `get_user_info`,
`get_active_usage_points`, `get_preferred_usage_points`, `get_meter_ids`,
`get_usage_point_info`, `get_log`, `get_readings`, `trigger_self_test` und `aclose`.
`create_async_clients_from_env()` erstellt analog zu `create_clients_from_env()` einen
Async-Client je Zugangsdatenpaar. Auch `async with` beendet den Client ordnungsgemäß;
`close()` ist bewusst async und heißt `aclose()`.

## Konfiguration über Umgebungsvariablen

Die `*_from_env`-Funktionen sind ausschließlich die Bequemlichkeitsschicht für
`.env`/Umgebungsvariablen. Der allgemeine programmatische Weg ist `create_client(...)`.

```dotenv
CONEXA_IP_ADDRESS=192.0.2.10
CONEXA_SERVER_HOSTNAME=ethe0300186023.sm
CONEXA_PORT=443

# Ein oder mehrere Zugangsdatensätze: unnummeriert oder nummeriert
CONEXA_USERNAME1=ihr-benutzername
CONEXA_PASSWORD1=ihr-passwort
CONEXA_USERNAME2=weiterer-benutzername
CONEXA_PASSWORD2=weiteres-passwort

# optional:
CONEXA_SCHEME=https
CONEXA_API_PATH=/smgw/m2m/
CONEXA_CERT_FILE=
CONEXA_VERIFY_SSL=true
CONEXA_TIMEOUT=30
```

```python
from smgw_theben_conexa import create_clients_from_env

clients = create_clients_from_env()  # lädt .env aus dem Arbeitsverzeichnis
try:
    for client in clients:
        client.connect()
        # ... API-Aufrufe ...
finally:
    for client in clients:
        client.close()
```

Die minimale [`.env.example`](.env.example) zeigt die Struktur mit zwei nummerierten Zugangsdatenpaaren. Bei einer IP-Verbindung mit eindeutigem DNS-SAN wird der TLS-Name automatisch aus dem gepinnten Zertifikat übernommen. `CONEXA_SERVER_HOSTNAME=<SAN-Name>` ist nur der optionale Override, etwa bei mehreren DNS-SANs.

Bestehende Prozessumgebungsvariablen haben Vorrang vor Einträgen in `.env`. Ein einzelnes unnummeriertes Paar `CONEXA_USERNAME`/`CONEXA_PASSWORD` funktioniert weiterhin mit `create_client_from_env()`. Bei genau einem nummerierten Paar oder mit `credential_index=1` wählt auch diese Funktion einen Datensatz aus; bei mehreren Paaren liefert sie einen erklärenden Fehler zugunsten von `create_clients_from_env()`.

## API im Überblick

| Methode | IF_GW_CON | Beschreibung |
|---|---|---|
| `get_gateway_info()` | A-2.2 | Gateway-ID, Zustand, Firmware, Zertifikate |
| `get_user_info()` | A-2.3 | Alle Tarifanwendungsfälle inkl. Abrechnungsperioden und Zählern |
| `get_active_usage_points()` | A-2.3 | Laufende Tarife, TAF 7 zuerst |
| `get_preferred_usage_points()` | A-2.3 | Je Zähler eine bevorzugte Tarifansicht; verhindert doppelte TAF-1/TAF-7-Werte |
| `get_meter_ids()` | A-2.3 | Eindeutige Zählernummern aus allen Usage Points |
| `get_usage_point_info(id, database=None)` | A-2.4 | TAF-Profil, Transparenz-Bit, Kanäle |
| `get_log(fromtime=..., totime=..., fromindex=..., count=...)` | A-2.5 | Logbuch mit validierten Parameterkombinationen |
| `get_readings(usage_point_id, database, channels=None, last_reading=False, fromtime=None, totime=None)` | A-2.6 | Messwerte, standardmäßig die letzten 24 Stunden |
| `trigger_self_test()` | A-2.7 | Selbsttest auslösen (max. einmal pro 10 Minuten) |

Nützliche Enums und Helfer:

- `DatabaseType`: `ORIGIN`, `DERIVED`, `CALCULATED`, `DAILY`
- `select_active_usage_points(points)`: alle laufenden Tarife, TAF 7 zuerst
- `select_preferred_usage_points(points)`: je Zähler TAF 7, sonst der laufende Tarif
- `group_usage_points_by_meter(points)`: Usage Points nach Zählern gruppieren
- `UsagePointInfo.channels(database=None)`: typisierte, dynamisch erkannte Kanäle
- `LogLevel`: `INFORMATIONAL`, `WARNING`, `ERROR`, `ALERT`

### Zähler, Tarife und OBIS-Codes

Die Bibliothek geht nicht von einem einzelnen Zähler und nicht von festen OBIS-Codes aus.
Das Modell folgt der Gateway-Struktur:

- Ein Gateway kann in den Usage Points **mehrere Zähler** nennen (`UsagePoint.meter` ist eine Liste). `group_usage_points_by_meter()` liefert die Zuordnung Zähler → Usage Points; `get_meter_ids()` die eindeutigen Zählernummern.
- Ein Usage Point kann auf mehrere Zähler verweisen. Die Gesamtzahl der Usage Points ist deshalb nicht die Zählerzahl.
- Ein Zähler kann **beliebig viele OBIS-Kanäle** haben. Die Bibliothek filtert nicht auf Bezug/Einspeisung; sie akzeptiert jeden nicht-leeren Kanal-Code in `channels`. `UsagePointInfo.channels("origin")` liefert die vom Gateway gemeldeten Kanäle inklusive `obis`, `scaler`, `unit` und Datenbankname, ohne feste OBIS-Liste.
- Das Gerät kann denselben Zähler über mehrere laufende Tarife sichtbar machen. Auf dem Testgateway lieferten TAF 1 und TAF 7 identische Readings. Für Auswertungen je Zähler daher `get_preferred_usage_points()` verwenden; `get_active_usage_points()` liefert bewusst alle laufenden Tarifansichten.
- Unterschiedliche Zugangsdaten desselben Gateways können unterschiedliche Kanäle sehen (z. B. Konto 1 nur Bezug, Konto 2 nur Einspeisung). `create_clients_from_env()` legt für jedes konfigurierte Zugangsdatenpaar einen Client an. Zum Zusammenführen von Werten eine OBIS-Angabe immer mit Zähler und Kontext (z. B. Zählernummer + OBIS, nicht OBIS allein) identifizieren.

### Discovery: sichtbare Zähler und OBIS-Kanäle

Welche Usage Points, Zähler und Kanäle ein Benutzer sehen darf, legt der Netzbetreiber
fest. Deshalb lässt sich das nicht vorab aus Konfigurationswerten ableiten, sondern
muss über das Gateway erkundet werden. `discover_gateway(clients)` liest diese
Berechtigungen pro Zugangsdatensatz aus, ohne fest eingebaute Zähler- oder OBIS-Listen:

```python
from smgw_theben_conexa import create_clients, discover_gateway

clients = create_clients(
    "ethe0300186023.sm",
    [("benutzer-bezug", "passwort-bezug"), ("benutzer-einspeisung", "passwort-einspeisung")],
)
for client in clients:
    client.connect(check_ping=False)

try:
    discovery = discover_gateway(clients, read_latest=True)
    for account in discovery.accounts:
        print(account.username, account.errors)
        for point in account.usage_points:
            print(
                point.taf_number,
                point.taf_description,
                point.is_running,
                [m.meter_id for m in point.meters],
            )
            for channel in point.channels:
                print(
                    channel.database,
                    channel.medium,
                    channel.obis,
                    channel.name,
                    channel.display_value,
                    channel.unit,
                    channel.factor,
                )
finally:
    for client in clients:
        client.close()
```

`discover_gateway()` ruft standardmäßig ausschließlich `user-info` und
`usage-point-info` auf. Mit `read_latest=True` werden zusätzlich die letzten
Origin-Werte geladen. Fehler werden in `account.errors` bzw. `point.errors` gesammelt;
die übrigen Konten und Usage Points werden weiter ausgelesen. Die Clients müssen vor
dem Aufruf verbunden sein.

Das Ergebnis ist vollständig aufgelöst und für die Weitergabe wie für die Ausgabe
geeignet: `DiscoveredChannel` enthält Datenbank, Medium, kanonischen OBIS-Code,
Bezeichnung, Einheit, Faktor und – sofern gelesen – den Anzeigewert (`display_value`),
Rohwert (`raw_value`) und die Erfassungszeit (`captured_at`). Die Gateway-Rohwerte
`source_obis`, `unit_code` und `scaler` bleiben ebenfalls erhalten. `has_errors`
zeigt an, ob das Ergebnis Teilfehler enthält.

Alternativ direkt auf der Kommandozeile mit allen Zugangsdatensätzen aus `.env`:

```powershell
uv run python hello_conexa.py --discover
```

Die Tabelle zeigt das aus dem OBIS-Code aufgelöste Medium, den kanonischen OBIS-Code
(z. B. `1-0:1.8.0`) und die Bezeichnung aus `obis-parser`. Die Spalte `Wert (origin)`
enthält den letzten Origin-Wert in der Anzeigeeinheit (z. B. `20.521,7743 kWh`), damit
du ihn direkt mit der Anzeige des Zählers vergleichen kannst. Die Spalte `Faktor`
zeigt den angewendeten Multiplikator `10^Scaler`: `Scaler=-1` wird also als `0,1`
angezeigt. Für die Spalte `Einheit` gilt: `Rohwert × Faktor = Wert in dieser Einheit`.
Bei `Wh` ergibt sich die Anzeige in kWh erst durch eine zusätzliche Division durch 1000.
Unbekannte Einheitencodes erscheinen als `Code <n>`. Die TAF-Kopfzeile ergänzt die
Nummer um ihre Bezeichnung aus `TAF_NAMES`, z. B. `7 · Zählerstandsgangmessung`.

```python
from smgw_theben_conexa import TAF_NAMES, taf_name

print(TAF_NAMES[1])  # "Datensparsamer Tarif"
print(TAF_NAMES[7])  # "Zählerstandsgangmessung"
print(taf_name("7"))  # "Zählerstandsgangmessung"
```

### Readings

- `channels` wird als Liste von OBIS-Codes übergeben:
  `channels=["0100010800ff", "0100020800ff"]`.
- Bei `last_reading=False` sind `fromtime` und `totime` optional. Werden beide weggelassen, fragt die Bibliothek die letzten 24 Stunden in UTC ab. Ein einzelner Zeitwert oder ein Zeitraum über 31 Tage wird lokal abgelehnt.
- Zeitangaben können ISO-8601-Strings oder `datetime`-Objekte sein; naive Werte gelten als UTC.
- `database` akzeptiert `DatabaseType` oder den passenden String, z. B. `"origin"`.

### OBIS-Codes

OBIS-Parsing, Medienklassifikation und der Katalog kommen aus
[`obis-parser`](https://pypi.org/project/obis-parser/). Die wichtigsten Typen werden
von `smgw_theben_conexa` direkt weitergereicht:

```python
from smgw_theben_conexa import OBIS, OBISMedium

obis = OBIS.parse("0100010800ff")  # auch "1.8.0", Kurz- oder Vollnotation
if obis:
    print(obis.canonical)  # "1-0:1.8.0"
    print(obis.medium)  # "Electricity" (OBISMedium.ELECTRICITY)
    print(obis.name)  # "Active energy import"
    print(obis.channel, obis.tariff)  # 0 0
    print(obis.decode().unit)  # "kWh"

print(OBISMedium.HEAT)  # "Heat"
```

Die früheren projektlokalen Parser- und Byte-Helfer (`parse_obis_code`,
`ObisCodeParts`, `obis_to_bytes`, `obis_from_bytes`) sowie `lookup_obis_code` und
`medium_from_obis_code` wurden entfernt. Für OBIS-Codes gilt jetzt das
`OBIS`-Modell von `obis-parser`; dessen Dokumentation beschreibt alle unterstützten
Notationen und Eigenschaften.

### Messwerte skalieren und Einheiten

Die Rohwerte vom Gateway werden durch `Channel.scaler` (Zehnerpotenz) und `Channel.unit` (DLMS-Einheitencode) interpretiert. Einheiten und Skalierung kommen aus `obis-parser` (`DLMSUnit`, `OBIS.scale_value()`); die Anzeige rechnet Energie auf kWh-Größen um:

```python
from decimal import Decimal
from smgw_theben_conexa import display_unit_name, dlms_unit_name, scale_reading

raw = scale_reading("12345678", "-1")  # Decimal('1234567.8') in Wh
display = scale_reading("12345678", "-1", unit_code="30")  # Decimal('1234.5678') in kWh
display_unit_name("30")  # 'kWh'
dlms_unit_name("30")  # 'Wh'
```

`Reading.scaled_value("-1", unit_code="30")` führt dieselbe Umrechnung direkt auf einem Messwert aus. Erkannt werden u. a. `30`→Wh/kWh, `27`→W, `31`→VAh/kVAh, `32`→varh/kvarh, `33`→A, `35`→V und `44`→Hz. Unbekannte Einheitencodes werden nicht geraten, sondern bleiben als `Code <n>` sichtbar.
Die Standardbedeutungen der übrigen `DLMSUnit`-Werte folgen `obis-parser`, z. B. `25`→J, `26`→J/h und `34`→C.

### Zeitmessung

Jeder Client führt seine Zeitmessungen in `timings`:

```python
from smgw_theben_conexa import RequestTiming, summarize_timings

for eintrag in client.timings:
    print(eintrag.method, eintrag.http_roundtrips, eintrag.gateway_seconds, eintrag.client_seconds)

summary = client.timing_summary
print(summary.calls, summary.gateway_seconds, summary.gateway_percent)
print(summary.client_seconds, summary.client_percent)
```

`RequestTiming` enthält `method`, `total_seconds`, `gateway_seconds`, `client_seconds`, `http_roundtrips` und den finalen HTTP-`status`. `gateway_seconds` ist die Summe aller Transport-Runden; `client_seconds` der Rest bis zum Ende der Methode inklusive JSON-Verarbeitung. `client.timing_summary` fasst diese Werte zusammen; `client.reset_timings()` leert die Liste. Die Messung ist für den synchronen und den asynchronen Client verfügbar.

### Medium- und OBIS-Codelisten

Die OBIS-Referenzdaten und Medienklassifikation kommen aus `obis-parser`. Dort stehen
der vollständige Katalog (`OBIS_CATALOG`), die Messmetadaten (`obis.decode()`) und
das Medium-Enum (`OBISMedium`) bereit:

```python
from smgw_theben_conexa import OBIS, OBISMedium

obis = OBIS.parse("0100010800ff")
if obis:
    print(obis.name)  # "Active energy import"
    print(obis.decode().unit)  # "kWh"
    print(obis.medium)  # "Electricity" (OBISMedium.ELECTRICITY)
print(OBISMedium.GAS)  # "Gas"
```

Anzeigenamen, Medienklassifikation und Katalog folgen den Konventionen von
`obis-parser`. Die früheren eigenen Kataloge, Enums und deutschen
Namensüberschreibungen (`OBIS_CODE_DEFINITIONS`, `ObisCodeDefinition`,
`ObisCodeType`, `EnergyDirection`, `MEDIUM_LABELS`, `Medium`) wurden entfernt.

### Historische Readings in 31-Tage-Blöcken

Ein Zeitraum über 31 Tage wird sequenziell in zulässige Fenster zerlegt:

```python
from smgw_theben_conexa import collect_readings, iter_readings

# Alle Blöcke zusammenführen (benötigt die Antworten aller Fenster im Speicher):
readings = collect_readings(
    client,
    usage_point_id,
    "origin",
    fromtime="2026-01-01T00:00:00Z",
    totime="2026-04-01T00:00:00Z",
)

# Oder blockweise verarbeiten und den Checkpoint nach dem Speichern setzen:
for chunk in iter_readings(
    client,
    usage_point_id,
    "origin",
    fromtime="2026-01-01T00:00:00Z",
    totime="2026-04-01T00:00:00Z",
):
    store(chunk.channels)  # eigene Verarbeitung/Speicherung
    checkpoint = chunk.totime
```

`iter_readings()` arbeitet sequenziell, teilt in Fenster von höchstens 31 Tagen und wartet standardmäßig 0,5 Sekunden zwischen zwei Requests. Ein `ReadingChunk` enthält Fensterbeginn, Fensterende und die Kanäle. Ein persistenter Checkpoint, automatische Wiederholversuche und die Suche nach Lücken bleiben Aufgabe des Aufrufers.

### VDE-AR-E-2418-6-Export

Die optionale Erweiterung `smgw-theben-conexa[vde]` wandelt vorhandene Gateway-Modelle in die VDE-AR-E-2418-6-Objekte um. Die Klassen sind aus dem TRuDI-XSD generiert (`xsdata`, zusätzliche Laufzeitabhängigkeit). Die Umwandlung orientiert sich am `HanAdapterJsonAdapter` von TRuDI: JSON-Abrufe bleiben der Ursprung, VDE-Objektmodell und XML entstehen im Client. Basis sind die Dokumentationen des REST API und der VDE-AR-E-2418-6 (Trudi).

```python
from smgw_theben_conexa import fetch_vde_usage_points, fetch_vde_xml

# Neuester Stand; ohne usage_point muss genau ein bevorzugter Punkt verfügbar sein.
xml = fetch_vde_xml(client)

# Zeitraum: wird automatisch in ≤31-Tage-Blöcke zerlegt.
xml = fetch_vde_xml(
    client,
    usage_point_id,
    fromtime="2026-01-01T00:00:00Z",
    totime="2026-04-01T00:00:00Z",
    include_logs=False,
)

# Objektstufe statt XML:
document = fetch_vde_usage_points(client, usage_point_id)
```

`fetch_vde_xml()` und `fetch_vde_usage_points()` übernehmen die komplette Abfragekette `smgw-info` → `usage-point-info` → `readings` (bei Historie in mehreren Fenstern) → optional `log`. Standardmäßig sind Logs aktiv (`log_count=100`); mit `include_logs=False` werden sie ausgelassen. Einzelne Usage Points können als Objekt oder ID übergeben werden.

Aus bereits geladenen Modellen lässt sich der Export auch ohne erneute  Gateway-Abfrage bauen:

```python
from smgw_theben_conexa import to_vde_xml

xml = to_vde_xml(
    smgw_info=client.get_gateway_info(),
    usage_point=usage_point,
    usage_point_info=details,
    readings=readings,  # list[ChannelReadings] für denselben Zeitraum
    logs=log_entries,  # optional
    database="origin",
)
```

Alternativ liefern `build_vde_usage_points(...)` und `render_vde_xml(document)` die Objekt- und XML-Stufe getrennt. Der Export enthält `UsagePoints`, `MeterReading`, `ReadingType`, `IntervalBlock`, `IntervalReading`, `LogEntry` sowie SMGW-/Zertifikats- und Tarifrahmendaten. Er ist als Datenexport gedacht; die TAF-Auswertung von TRuDI (z. B. TAF-2-Berechnungen) wird nicht nachgebildet.

Die XSD-Prüfdateien und die generierten Module tragen einen Herkunftskopf mit Quell-URL, Abrufdatum und Quell-Lizenz. Die Einordnung der unterschiedlichen Lizenzhinweise steht in [tests/schemas/vde2418/README.md](tests/schemas/vde2418/README.md).

Die beiden Lizenztexte des TRuDI-Repositories (MIT, Copyright (c) 2017 DZG Metering GmbH; Apache License 2.0) und die Hinweise zu EnergyOS/NAESB stehen in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) und sind im Paket unter `src/smgw_theben_conexa/vde2418/LICENSE.TRuDI-*.txt` enthalten. Zusätzlich wird der in der TRuDI-Installation angezeigte Lizenzhinweis mit Copyright (c) Arbeitskreis Bundesdisplay als `LICENSE.TRuDI-Application.txt` mitgeliefert.

### Log

Nur die in IF_GW_CON A-2.5 erlaubten Kombinationen werden an das Gateway esendet: `fromtime`, `totime`, `fromtime+totime`, `fromindex`, `count`, `fromindex+count`, `fromtime+count`, `fromtime+totime+count` sowie keine Parameter. `count` wird auf 1500 begrenzt.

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
with create_client("ethe0300186023.sm", username="user", password="secret") as client:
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

`ConexaAuthenticationError` ist eine Unterklasse von `ConexaAPIError`. HTTP 401 wird als Authentifizierungsfehler, ungültiges JSON oder eine falsche Struktur als
`ConexaProtocolError` und Transport-/TLS-Fehler als `ConexaNetworkError` gemeldet.

### Änderungen in 0.2.0

- Das Protokoll wird nicht mehr aus dem Port abgeleitet. Standard ist HTTPS; `scheme="http"` muss ausdrücklich gesetzt werden.
- `connect()` validiert standardmäßig per `smgw-info` (abschaltbar mit `validate=False`).
- Theben-MD5-Workaround für Digest Auth; TLS-Mindestversion 1.2.
- `channels` verwendet das vom Gerät erwartete `obis`-Feld.
- Standard-Timeout 30 statt 10 Sekunden.
- Fehlerklassen werden korrekt zugeordnet; ungültige Antworten schlagen laut fehl.
- Zertifikatspins liegen im Benutzerprofil statt im aktuellen Arbeitsverzeichnis.
- Alte Prototyp-Skripte sind nicht Teil des Pakets.

Die vollständige Historie steht in [CHANGELOG.md](CHANGELOG.md).

## Entwicklung mit uv

Der Bibliothekscode liegt unter `src/smgw_theben_conexa/`; der Kompatibilitäts-Shim für den alten Import `conexa_client` liegt unter `src/conexa_client.py`. Tests, Beispiele und Dokumentation bleiben auf der obersten Ebene.

```bash
uv sync --dev
uv run pytest
uv run pytest --cov=smgw_theben_conexa --cov-report=term-missing
uv run ruff check .
uv run ruff format --check .
uv build
uv run twine check dist/*
```

Die Tests laufen vollständig offline. HTTP-, Redirect-, Digest- und TLS-Szenarien werden gegen lokale Testserver mit eigenen Testzertifikaten geprüft; es werden keine echten Zählerdaten und keine Zugangsdaten benötigt.

## Dokumentation und Herkunft

- [Schnittstellenbeschreibung IF_GW_CON](Docs/Schnittstellenbeschreibung_IF_GW_CON.md)
- [Requests und Antworten](Docs/Requests-und-Antworten.md) – Arbeitsdokument zu  Live-Abruf, Zeiträumen, Backfill und den Antwortformen
- Die früheren Lern- und Debug-Skripte sind nicht mehr Bestandteil des Repositories; ihre Erkenntnisse sind in Bibliothek und Tests eingeflossen.

## Lizenz

MIT – siehe [LICENSE](LICENSE).
