# Requests und Antworten der CONEXA-Schnittstelle

Arbeitsdokument für die Weiterentwicklung von `smgw-theben-conexa`.
Es beschreibt die benötigten Requests für einen Live-Abruf, für historische
Backfills und für das Logbuch sowie die jeweiligen Antwortformen.

**Hinweis:** Alle Beispiele sind synthetisch und gekürzt. Echte Zugangsdaten,
Zertifikate, Messwerte und Zählernummern gehören nicht in diese Dokumentation.
Die verbindliche Quelle für Feldnamen und Statuscodes ist die
[IF_GW_CON-Schnittstellenbeschreibung](Schnittstellenbeschreibung_IF_GW_CON.md).

## 1. Verbindung und gemeinsamer Request-Aufbau

- Transport: HTTPS auf Port `443` (TLS-Zertifikat des Gateways wird per TOFU
  gepinnt; bei Verbindung per IP wird ein eindeutiger DNS-SAN aus dem Zertifikat
  abgeleitet).
- Authentifizierung: HTTP Digest. Die Firmware bietet teils SHA-256 und MD5 an,
  akzeptiert aber nur MD5. Die Bibliothek erzwingt daher MD5.
- Einstiegspunkt: `POST https://<gateway>:443/smgw/m2m/`.
- Der Einstiegspunkt antwortet nach erfolgreicher Authentifizierung mit
  `307 Temporary Redirect`. Die `Location` zeigt auf die benutzerspezifische URL
  `/smgw/m2m/<user-id>/json`. Der Client merkt sich diese URL für weitere Aufrufe.
- Alle JSON-Methoden sind `POST` mit `Content-Type: application/json`.
- Ein Aufruf wird **nicht parallel** zu einem anderen Aufruf an dasselbe Gateway
  gesendet. Insbesondere beim Backfill wird sequenziell gearbeitet und zwischen
  den Anfragen eine kurze Pause eingelegt.

Beispielhafter Aufbau eines Requests auf der aufgelösten URL:

```http
POST /smgw/m2m/<user-id>/json HTTP/1.1
Host: <gateway>
Authorization: Digest ...
Content-Type: application/json
Accept: application/json

{"method": "smgw-info"}
```

Antworten haben 200 mit JSON-Inhalt. Ungültige Parameter liefern meist 400,
fehlende/falsche Authentifizierung 401 (Digest-Challenge), ungültige Pfade 404,
unpassende Methoden 405 und interne Fehler 500. Der Client übersetzt diese in
die `Conexa*Error`-Klassen.

Die Antworten enthalten jeweils mindestens `method`, `version` und
`elapsed-time`. `elapsed-time` ist eine Angabe des Gateways und kein
Ersatz für die lokale Zeitmessung in `client.timings`.

## 2. Welche Requests braucht ein Live-Abruf?

Für den aktuellen Snapshot in `HelloConexa` werden pro Konto diese Schritte
benötigt:

1. `smgw-info` – Gateway-ID, Firmware, Status.
2. `user-info` – verfügbare TAFs/Verträge und Usage-Point-IDs.
3. `usage-point-info` – Kanäle des gewählten Usage Points inklusive OBIS,
   Scaler und Einheitencode.
4. `readings` mit `last-reading: true` und den gewünschten Kanälen.

`HelloConexa` bevorzugt pro Zähler TAF 7; weitere laufende TAFs (z. B. TAF 1)
werden nicht zusätzlich als Dublette gelesen. `smgw-info` wird nur für das
erste verbundene Konto benötigt.

## 3. Die Requests im Einzelnen

### 3.1 `smgw-info`

Request:

```json
{"method": "smgw-info"}
```

Beispielantwort:

```json
{
  "elapsed-time": "52 milliseconds",
  "method": "smgw-info",
  "version": "1.2.0",
  "smgw-info": {
    "smgw-id": "ethe0300004261",
    "smgw-state": "a0000000",
    "smgw-time": "2026-01-15T10:55:44Z",
    "firmware-info": {
      "component": "Firmware",
      "hash": "b27dfcc0fbcf8939071ca5e6584e8dc3ce32b06b960316c3432018046bb2cc44",
      "version": "v3.87.0-cc"
    },
    "certificates": {
      "han": {"tls": "2d2d2d2d..."},
      "wan": [{"cert-index": "0", "sig": "3082...", "sub-ca": "3083..."}]
    }
  }
}
```

Python: `client.get_gateway_info()` → `SmgwInfo`.

### 3.2 `user-info`

Request:

```json
{"method": "user-info"}
```

Beispielantwort (ein Usage Point):

```json
{
  "elapsed-time": "7 milliseconds",
  "method": "user-info",
  "version": "1.2.0",
  "user-info": {
    "usage-points": [
      {
        "usage-point-id": "TEST.taf7.sm",
        "usage-point-name": "Haushalt TAF 7",
        "metering-point-id": "DE0000000000000000000000000TEST",
        "taf-number": "7",
        "taf-state": "running",
        "start-time": "2025-01-01T00:00:00Z",
        "end-time": "",
        "capture-time": "00:00:00",
        "delivery-id": "emt-test",
        "on-demand-profile-configured": "true",
        "billing-Periods": [
          {"start-time": "2026-01-01T00:00:00Z", "end-time": "2026-01-01T00:15:00Z"}
        ],
        "meter": [{"meter-id": "TESTMETER0001"}]
      }
    ]
  }
}
```

Wichtige Felder:

- `usage-point-id`: ID für `usage-point-info` und `readings`; nicht selbst konstruieren.
- `taf-number`: Tarifanwendungsfall, z. B. `1`, `2`, `6`, `7`.
- `taf-state`: u. a. `running`, `ready`, `archive` (nur laufende Werte sind aktuell nutzbar).
- `billing-Periods`: Start/Ende der Abrechnungsperioden (TAF 7 hat typischerweise keine).
- `start-time` / `end-time`: Gültigkeit des Contracts.
- `meter`: Liste der beteiligten Zähler.

Python: `client.get_user_info()` → `list[UsagePoint]`;
`client.get_preferred_usage_points()` wählt daraus pro Zähler TAF 7, sonst einen
laufenden Vertrag.

### 3.3 `usage-point-info`

Request:

```json
{
  "method": "usage-point-info",
  "usage-point-id": "TEST.taf7.sm",
  "database": "origin"
}
```

`database` ist optional. Mögliche Werte sind `origin`, `derived`, `calculated`
(nur TAF 2) und `daily`. Für TAF 7 ist `origin` die originale Messwertliste.

Beispielantwort (gekürzt):

```json
{
  "elapsed-time": "11 milliseconds",
  "method": "usage-point-info",
  "version": "1.2.0",
  "usage-point-info": {
    "usage-point-id": "TEST.taf7.sm",
    "usage-point-name": "Haushalt TAF 7",
    "taf-profile": "3082116b06092a8648...",
    "transparency-bit": "true",
    "emts": ["emt-test.sm"],
    "databases": [
      {
        "database": "origin",
        "channels": [
          {"obis": "0100010800ff", "scaler": "-1", "unit": "30"}
        ]
      }
    ]
  }
}
```

Der Kanal liefert die drei für die Anzeige benötigten Metadaten:

- `obis`: zwölfstelliger OBIS-Code, z. B. `0100010800ff` = `1.8.0`
  (Wirkenergie Bezug gesamt).
- `scaler`: Zehnerpotenz; hier `-1` → Rohwert × 10⁻¹.
- `unit`: physikalischer Einheitencode; `30` = Wh, `27` = W,
  `32` = varh usw.

Python: `client.get_usage_point_info(usage_point_id, "origin")` →
`UsagePointInfo`; `details.channels("origin")` liefert `Channel`-Objekte.

> In der Spezifikation wird an einer Stelle `channel` als Objektname genannt.
> TRuDI, der EnergyManager und die Live-Abfragen verwenden tatsächlich den
> Schlüssel `obis` in `channels`. Die Bibliothek sendet deshalb
> `channels: [{"obis": "0100010800ff"}]`.

### 3.4 `readings` – aktueller Wert

Request:

```json
{
  "method": "readings",
  "usage-point-id": "TEST.taf7.sm",
  "database": "origin",
  "channels": [{"obis": "0100010800ff"}],
  "last-reading": true
}
```

Bei `last-reading: true` werden `fromtime` und `totime` ignoriert.
`channels` ist optional; ohne Angabe liefert das Gateway alle vorhandenen
Kanäle.

Beispielantwort (ein Kanal, ein Wert):

```json
{
  "elapsed-time": "15 milliseconds",
  "method": "readings",
  "version": "1.2.0",
  "readings": {
    "channels": [
      {
        "obis": "0100010800ff",
        "readings": [
          {
            "value": "1234567",
            "capture-time": "2026-01-15T10:29:57Z",
            "target-time": "2026-01-15T10:30:00Z",
            "cosem-status": "e002000000000000",
            "meter-status": "00000000",
            "smgw-status": "e0020000",
            "owner-number": "taf1.sm",
            "signature": null
          }
        ]
      }
    ],
    "records": "1"
  }
}
```

`value` ist ein Rohwert und muss mit `scaler` und `unit` des Kanals aus
`usage-point-info` interpretiert werden. Die Statusfelder können je nach
Zähler/Tarif abweichen; `signature` kann `null` oder ein hex-kodierter String
sein. Ein Kanal kann bei historischen Abfragen mehrere `readings` enthalten.

Python:
`client.get_readings(usage_point_id, "origin", channels=[...], last_reading=True)`
→ `list[ChannelReadings]`.

### 3.5 `readings` – Zeitraum und Backfill

Für einen historischen Zeitraum:

```json
{
  "method": "readings",
  "usage-point-id": "TEST.taf7.sm",
  "database": "origin",
  "channels": [{"obis": "0100010800ff"}],
  "last-reading": false,
  "fromtime": "2026-01-01T00:00:00Z",
  "totime": "2026-01-15T00:00:00Z"
}
```

Regeln:

- `fromtime`/`totime` sind ISO-8601-Zeitstempel in **UTC** (mit `Z` senden).
- `last-reading` muss `false` sein; `fromtime` und `totime` müssen zusammen
  angegeben werden.
- Der Zeitraum zwischen `fromtime` und `totime` darf maximal **31 Tage** lang sein.
- Laut Spezifikation gilt `t > fromtime` und `t <= totime`; die Bibliothek
  prüft `fromtime < totime`.
- Die Antwort hat dieselbe `readings.channels`-Struktur wie beim Live-Abruf,
  typischerweise mit mehreren Einträgen in `readings`.
- Ohne Zeitraum verwendet die Bibliothek die letzten 24 Stunden
  (`last_reading=False`), sofern der Aufrufer nichts anderes vorgibt.

#### Backfill über mehrere Chunks

Ein großer Zeitraum wird nicht in einem Request gelesen. Der Client zerlegt ihn
in Blöcke von höchstens 31 Tagen, entweder vom Ende rückwärts oder vom Aufrufer
geliefert. Ein möglicher Backfill-Ablauf:

1. Start und Ende in UTC festlegen.
2. In Blöcke von maximal 31 Tagen zerlegen; letzter Block wird auf den
   Startzeitpunkt gekürzt.
3. Für jeden Block `readings` mit `last-reading: false` senden.
4. Antwort sofort verarbeiten/speichern; Checkpoint erst danach fortschreiben.
5. Bei transienten Fehlern nur den fehlgeschlagenen Block wiederholen.
6. Zwischen Blöcken ca. 500 ms warten; keine parallelen Requests.
7. Bei einem rein automatischen Maximal-Backfill darf die Suche nach zwei
   aufeinanderfolgenden leeren Blöcken beendet werden. Bei explizit angefordertem
   Zeitraum niemals früh abbrechen.

Ein Zählwerk kann je nach Modell bis zu ca. **700 Tage** Historie vorhalten. Der
EnergyManager verwendet deshalb für den ersten automatischen Backfill einen
Startwert von 800 Tagen rückwärts (Puffer) und liest rückwärts. Die tatsächliche
Verfügbarkeit ist je Zählwerk und Datenbanktyp unterschiedlich.

Python-Bausteine heute:

```python
readings = client.get_readings(
    usage_point_id,
    "origin",
    channels=["0100010800ff"],
    fromtime="2026-01-01T00:00:00Z",
    totime="2026-01-15T00:00:00Z",
)
```

Die Bibliothek zerlegt Zeiträume mit `iter_time_windows()` beziehungsweise
`iter_readings()` sequenziell in Fenster von höchstens 31 Tagen. `collect_readings()`
führt die Antworten zusammen; `fetch_vde_usage_points()` nutzt dies auch für den
VDE-Export. Ein persistenter Checkpoint, automatische Wiederholversuche und eine
automatische Lücken-/Leersuche bleiben beim Aufrufer.

### 3.6 `log`

Request:

```json
{
  "method": "log",
  "fromtime": "2026-01-01T00:00:00Z",
  "totime": "2026-01-15T00:00:00Z",
  "count": 100
}
```

Erlaubte Kombinationen der Optionalparameter:

- keine Parameter
- `fromtime`
- `totime`
- `fromtime` + `totime`
- `fromindex`
- `count`
- `fromindex` + `count`
- `fromtime` + `count`
- `fromtime` + `totime` + `count`

Nicht erlaubt sind z. B. `totime`+`count`, `fromindex`+`fromtime` oder
`fromtime`+`totime`+`fromindex`. `count` ist positiv, wird auf maximal **1500**
Einträge pro Anfrage begrenzt. Ohne `count` liefert das Gateway höchstens 1500
Einträge. Bei einer größeren Menge muss der Aufrufer anhand des letzten Index
weiterlesen.

Beispielantwort (ein Eintrag):

```json
{
  "elapsed-time": "8 milliseconds",
  "method": "log",
  "version": "1.2.0",
  "log": {
    "entries": [
      {
        "index": "100",
        "record-number": "R-100",
        "event-id": "16001",
        "event-sub-id": "0",
        "level": "1",
        "outcome": "0",
        "vendor-id": "BSI",
        "subject-identity": "TEST.taf1.sm",
        "user-identity": "TEST.consumer.sm",
        "time": "2026-01-15T10:00:00Z",
        "message": "Beispiel-Logeintrag",
        "version": "1"
      }
    ],
    "records": "1"
  }
}
```

Python: `client.get_log(...)` → `list[LogEntry]`.

### 3.7 `self-test`

Request:

```json
{"method": "self-test"}
```

Antwort:

```json
{"elapsed-time": "5 milliseconds", "method": "self-test", "version": "1.2.0"}
```

Dies ist kein Lesebefehl und wird von `HelloConexa` nicht aufgerufen.
Er schreibt bzw. beeinflusst das Verhalten des Gateways.

## 4. Der alternative XML-/COSEM-Pfad

Der Theben-TRuDI-Adapter enthält zusätzlich einen XML-Adapter. Das Gateway kann
beim Einstieg statt `.../json` auch eine `Location` auf `.../getdata` liefern.
Dann sind folgende **GET**-Aufrufe möglich (Auszug aus dem Adapter):

```text
GET /smgw/m2m/<user-id>/getdata?request=userinfo
GET /smgw/m2m/<user-id>/getdata?request=smgwinfo
GET /smgw/m2m/<user-id>/getdata?request=lastreading&usagepoint=<usage-point-id>
GET /smgw/m2m/<user-id>/getdata?request=data&usagepoint=<usage-point-id>&log=false&readings=true&start=<ISO-UTC>&end=<ISO-UTC>&signvalues=true
```

Die Antwort ist bereits XML im Namespace `http://vde.de/AR_2418-6.xsd`
(VDE-AR-E 2418-6). Das ist ein XML-Webservice, kein roher DLMS-/COSEM-APDU.

**Verfügbarkeit:** Mit den aktuell konfigurierten Zugangsdaten liefert
`GET /smgw/m2m` immer eine `Location` auf `/json`; die `getdata`-Pfade antworten
mit 404. Ob `Accept`- oder `User-Agent`-Header den Modus ändern, wurde geprüft:
nein. TRuDI kann trotzdem mit diesen Zugangsdaten arbeiten, weil sein
`HanAdapterJsonAdapter` die JSON-Antworten in VDE-AR-E-2418-6-Objekte umwandelt.

## 5. Zuordnung zu den Python-Modellen

| Request | Python-Methode | Ergebnis |
|---|---|---|
| `smgw-info` | `get_gateway_info()` | `SmgwInfo` |
| `user-info` | `get_user_info()` / `get_preferred_usage_points()` | `list[UsagePoint]` |
| `usage-point-info` | `get_usage_point_info(id, database)` | `UsagePointInfo`, `Channel` |
| `readings` | `get_readings(...)` | `list[ChannelReadings]` mit `Reading` |
| `log` | `get_log(...)` | `list[LogEntry]` |
| `self-test` | `trigger_self_test()` | `bool` |

Zusätzliche Client-Bausteine:

- `client.timings`: `RequestTiming` je Aufruf mit `gateway_seconds`,
  `client_seconds`, `http_roundtrips`, `status`.
- `client.timing_summary`: summierte Zeitmessung.
- `obis_to_bytes()` / `obis_from_bytes()` / `parse_obis_code()`: OBIS-Konvertierung.
- `scale_reading(..., unit_code=...)`: exakte Dezimalskalierung und Anzeigeeinheit.
- `lookup_obis_code()` und `OBIS_CODE_DEFINITIONS`: Bezeichnungen aus der Codeliste.

## 6. Offene Punkte

- Ein COSEM-/XML-Modus (`getdata`) muss mit einem dafür freigeschalteten Zugang
  getestet werden; mit den vorhandenen Konten ist er nicht erreichbar.
- Die Abbildung von JSON auf VDE-AR-E-2418-6 (`UsagePoints`, `MeterReading`,
  `ReadingType`, `IntervalBlock`, `IntervalReading`, UOM-Mapping, Log-Einträge)
  ist in `src/smgw_theben_conexa/vde.py` als optionaler Export implementiert.
  TRuDis `HanAdapterJsonAdapter` dient dabei als Referenz; die eigenständige
  TAF-Berechnung von TRuDI ist nicht Bestandteil des Exports.
- Sequenzielles Chunking und das Zusammenführen über mehrere 31-Tage-Fenster sind
  mit `iter_time_windows()`, `iter_readings()` und `collect_readings()` umgesetzt.
  Ein persistenter Checkpoint, automatische Wiederholversuche, Lücken-/Leersuche
  und Fortschritts-Callbacks sind noch nicht Bestandteil der Bibliotheks-API.
