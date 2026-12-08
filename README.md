# phamos Datafox

Bindet Datafox-EVO-Zeiterfassungsterminals per HTTP(S) an ERPNext/HRMS an, ohne PC und ohne Datafox Talk dazwischen.

- **Terminal → ERPNext:** Jede Buchung kommt als HTTP-POST an und wird als *Employee Checkin* angelegt. Der Mitarbeiter wird über das Feld *Attendance Device ID* gefunden, das die Ausweisnummer enthält.
- **ERPNext → Terminal:** Ändert sich ein Mitarbeiter (neu, Ausweis, Name, Status), holt sich jedes Terminal beim nächsten Kontakt den Personalstamm neu.

Grundlage ist das Datafox-Datenprotokoll HTTP(S), Level 1.

## Installation

```bash
bench get-app https://github.com/phamos-eu/phamos_datafox
bench --site <site> install-app phamos_datafox
```

Auf Frappe Cloud: App in der Bench-Gruppe hinzufügen und auf der Site installieren.

## Einrichtung in ERPNext

1. In **Datafox Settings** einen *Zugangs-Token* setzen (zufällig, ca. 24 Zeichen) und optional *Buchen als Benutzer* wählen. Basic Auth geht nicht: Frappe schickt keine Login-Aufforderung, und das Terminal sendet seine Zugangsdaten erst nach einer.
2. Bei jedem Mitarbeiter die Ausweisnummer in *Attendance Device ID* eintragen.
3. **Datafox Settings** öffnen, die Feldnamen prüfen (Standard: Setup „EVO 3.5 PZE Mifare“) und *Aktiviert* setzen.

## Einrichtung im Datafox-Setup (Datafox Studio IV)

| Einstellung | Wert |
|---|---|
| Kommunikation | HTTP, Level 1, Methode POST |
| Server | `https://<site>.frappe.cloud` (Port 443) |
| URI Senden | `/api/method/dfx?k=<Zugangs-Token>` (max. 63 Zeichen) |
| DNS | `com.dns[0].ip` auf den Router setzen, 0.0.0.0 löst nichts auf |
| Liste | `PersonalstammPZE` mit den Spalten `ID` (Ausweisnummer) und `Name` |

Für HTTPS braucht das Terminal eventuell das Root-Zertifikat der Site (Frappe Cloud: Let's Encrypt, *ISRG Root X1*) im PEM-Format. Es wird über Datafox Studio unter *Konfiguration → Zertifikate übertragen* aufgespielt; danach das Terminal neu starten. Unterstützt werden TLS 1.1 und 1.2.

## Endpunkte

| Pfad | Zweck |
|---|---|
| `POST /api/method/dfx` | Buchungen, Alive- und Systemmeldungen. Antwort `df_api=1`, gegebenenfalls mit `&df_setup_list=PersonalstammPZE,/api/method/dfxl` |
| `GET /api/method/dfxl` | Personalstamm als Listendatei |

Die kurzen Aliase sind nötig, weil das Terminal für die Sende-URI höchstens 63 Zeichen akzeptiert.

## Verhalten

- Gebucht werden nur Kommen (Kennung `K`) und Gehen (Kennung `G`), wie im Setup „EVO 3.5 PZE Mifare“. Jede andere Kennung, etwa für Pause, landet als *Fehler* im Log und wird nicht gebucht.
- Jede Buchung landet zuerst in **Datafox Booking Log**. Doppelt gesendete Datensätze werden am Inhalt erkannt und nur quittiert.
- Klappt die Zuordnung nicht, etwa wegen eines unbekannten Ausweises, wird die Buchung trotzdem quittiert, damit das Terminal nicht hängen bleibt. Der Log steht dann auf *Fehler* und lässt sich mit *Erneut verarbeiten* nachholen.
- Ist die App nicht aktiviert, antwortet der Endpunkt mit 503. Das Terminal behält seine Buchungen dann und sendet sie später.

## Noch am Gerät zu prüfen

- Das genaue Dateiformat der Listen-Datei (Trennzeichen, Kopfzeile) gegen Kapitel 2.2.3.2.19 und Anhang A der Datafox-Protokoll-Doku abgleichen. Trennzeichen und Kopfzeile lassen sich in den Datafox Settings umstellen.
