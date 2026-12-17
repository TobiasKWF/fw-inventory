# FW Inventory

Mobile Inventarverwaltung für Feuerwehren. Jede Inventarposition wird ausschließlich über ihre Barcode-Kennung identifiziert (z. B. `WFAB031` oder `CFK 021`). Ein separater Artikelname wird nicht erfasst.

## Status und Ablauf
- **Verfügbar:** Gerät ist im Bestand und kann von normalen Nutzern eingebucht werden.
- **Eingebucht:** Gerät ist einem Standort/Fahrzeug zugeordnet (HLF-T, HLF-B, TLF16/25, DLK, GWA oder Lager).
- **Werkstatt:** Wird automatisch gesetzt, sobald ein eingebuchtes Gerät ausgebucht wird. Normale Nutzer können es nicht erneut einbuchen.
- **Werkstatt → Verfügbar:** Ausschließlich Gerätewarte können ein Gerät nach Prüfung wieder freigeben. Erst danach ist eine erneute Einbuchung möglich.

## Funktionen
- Barcode-Scan über Smartphone-Kamera (iOS und Android, Browser)
- Unterstützung von EAN/Code 128/QR sowie alphanumerischen Kennungen
- Mobile Gerätebuchungsseite für Ein- und Ausbuchungen
- Separater, passwortgeschützter Gerätewartbereich für das gesamte Inventar
- Gerätewarte können neue Kennungen als **Verfügbar** anlegen
- Gerätewarte können Geräte aus **Werkstatt** auf **Verfügbar** zurücksetzen
- Bewegungs-Historie mit Zeitstempel, Standort und optionaler Notiz
- SQLite-Datenbank persistent unter `/mnt/cache/appdata/fw-inventorydata/`

## Unraid ohne Docker Compose (empfohlen)

Das Docker-Image wird nach jedem Push auf den Branch `main` automatisch gebaut und unter `ghcr.io/tobiaskwf/fw-inventory:latest` veröffentlicht.

In Unraid unter **Docker → Add Container** einen Container mit folgenden Einstellungen anlegen:

| Einstellung | Wert |
|---|---|
| Name | `fw-inventory` |
| Repository | `ghcr.io/tobiaskwf/fw-inventory:latest` |
| Network Type | `Bridge` |
| Port | Host `7095` → Container `8080` (TCP) |
| Appdata-Pfad | Host `/mnt/cache/appdata/fw-inventorydata` → Container `/app/data` |
| Restart Policy | `Unless stopped` |

Unter **Environment Variables** folgende Variablen hinzufügen:

| Variable | Wert |
|---|---|
| `GERAETE_WART_PASSWORD` | Eigenes Gerätewart-Passwort |
| `SECRET_KEY` | Zufälliger Schlüssel, erzeugt mit `openssl rand -hex 32` |
| `DATABASE_PATH` | `/app/data/inventory.db` |
| `COOKIE_SECURE` | `0` bei direktem HTTP, `1` bei ausschließlicher HTTPS-Nutzung |
| `APP_PASSWORD` | Optionales gemeinsames Passwort für die normale Gerätebuchungsseite |

Der Container läuft mit UID/GID `99:100`, passend zu Unraid. Vor dem ersten Start das Datenverzeichnis anlegen und Berechtigungen setzen:

```bash
mkdir -p /mnt/cache/appdata/fw-inventorydata
chown -R nobody:users /mnt/cache/appdata/fw-inventorydata
```

Danach **Apply** klicken. Die Anwendung ist unter `http://SERVER-IP:7095` erreichbar, der Gerätewartbereich unter `http://SERVER-IP:7095/geraetewart/login`.

**Wichtig:** Das Image wird durch GitHub Actions gebaut. Nach dem ersten erfolgreichen Workflow-Lauf muss das Paket `fw-inventory` in GitHub unter **Packages** gegebenenfalls auf **Public** gestellt werden, damit Unraid es ohne GHCR-Anmeldung herunterladen kann. Für Updates im Unraid-Docker-Tab beim Container **Check for Updates** und anschließend **Update** ausführen. Die Datenbank bleibt im Appdata-Verzeichnis erhalten.

## Docker Compose (Alternative) / Unraid
Die Anwendung verwendet das Docker-Bridge-Netzwerk und ist über Port **7095** erreichbar (Host-Port 7095 → Container-Port 8080).

1. In der Verzeichnisfreigabe der Compose-Datei die `.env`-Datei anlegen bzw. aktualisieren:
   ```bash
   cp .env.example .env
   ```
2. In `.env` mindestens ein eigenes Gerätewart-Passwort und einen zufälligen Session-Schlüssel setzen:
   ```env
   GERAETE_WART_PASSWORD=HIER_EIN_LANGES_EIGENES_PASSWORT_SETZEN
   SECRET_KEY=HIER_EINEN_ZUFAELLIGEN_64_STELLIGEN_HEX_SCHLUESSEL_EINTRAGEN
   COOKIE_SECURE=0
   ```
   Optional schützt `APP_PASSWORD` zusätzlich die normale Gerätebuchungsseite mit einem gemeinsamen Passwort.
3. Container aktualisieren:
   ```bash
   docker compose up -d --build
   ```

- Gerätebuchung: `http://SERVER-IP:7095`
- Gerätewart / Inventar: `http://SERVER-IP:7095/geraetewart/login`

Die Datenbank liegt persistent im Host-Verzeichnis `/mnt/cache/appdata/fw-inventorydata/` (im Container unter `/app/data`). Vor dem ersten Start mit dieser Mount-Konfiguration müssen vorhandene Daten aus dem bisherigen Docker-Volume `fw_inventory_data` in dieses Verzeichnis kopiert werden, falls dort bereits Geräte erfasst wurden. Andernfalls startet die Anwendung mit einer neuen, leeren Datenbank. Die Aktualisierung migriert vorhandene Statuswerte: bisherige **Ausgebucht**-Geräte werden in **Werkstatt** übernommen; bisherige **Eingebucht**-Geräte bleiben eingebucht. Bestehende Geräte und Bewegungen bleiben erhalten. Das Volume wird beim Neuaufbau des Containers nicht gelöscht; vor Updates dennoch sichern.

## Umgebungsvariablen
- `APP_PASSWORD`: optionales gemeinsames Passwort für die Gerätebuchungsseite.
- `GERAETE_WART_PASSWORD`: separates, erforderliches Passwort für den Gerätewartbereich.
- `SECRET_KEY`: zufälliger, geheimer Flask-Session-Schlüssel; unbedingt ändern.
- `DATABASE_PATH`: Datenbankpfad; Standard im Container `/app/data/inventory.db`.
- `COOKIE_SECURE`: auf `1` setzen, wenn ausschließlich HTTPS verwendet wird.

Schlüssel erzeugen: `openssl rand -hex 32` (den vollständigen Ausgabewert in `SECRET_KEY` eintragen). Ohne gültigen Schlüssel mit mindestens 32 Zeichen startet die Anwendung absichtlich nicht. Der Container läuft mit UID/GID `99:100`, passend zum üblichen Unraid-Benutzer `nobody:users`. Falls das Datenverzeichnis noch nicht beschreibbar ist, einmalig auf Unraid ausführen: `mkdir -p /mnt/cache/appdata/fw-inventorydata && chown -R nobody:users /mnt/cache/appdata/fw-inventorydata`. Bei Zugriff ausschließlich über HTTPS `COOKIE_SECURE=1` setzen; bei direktem HTTP-Zugriff im internen Netz muss der Wert `0` bleiben.

## Kamera / HTTPS
Browser erlauben Kamerazugriff nur in einem sicheren Kontext (HTTPS; localhost ist eine Ausnahme). Für die Nutzung per iPhone oder Android daher über einen HTTPS-Reverse-Proxy bereitstellen. Die Scanner-Bibliothek wird aktuell von unpkg.com geladen; für vollständig offlinefähigen Betrieb kann sie lokal eingebunden werden.

Die Service-Worker-Registrierung liegt unter `/sw.js`; Login- und Gerätewart-Seiten sowie API-Antworten werden nicht offline zwischengespeichert.

## Hinweise
- Ohne `APP_PASSWORD` ist die Gerätebuchungsseite im vertrauenswürdigen internen Netz ohne Anmeldung erreichbar.
- Der Gerätewartbereich bleibt unabhängig davon durch `GERAETE_WART_PASSWORD` geschützt.
- Das Passwortmodell ist rollenbasiert mit gemeinsamen Passwörtern, keine individuelle Benutzerverwaltung.
- Vor Updates die Datenbank bzw. das Docker-Volume sichern.
- Kein revisionssicheres Lager- oder Geräteprüfsystem.
