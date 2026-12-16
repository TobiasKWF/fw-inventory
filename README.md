# FW Inventory

Mobile Inventarverwaltung für Feuerwehren. Jede Inventarposition wird ausschließlich über ihre Barcode-Kennung identifiziert (z. B. `WFAB031` oder `CFK 021`) und mit **Eingebucht** oder **Ausgebucht** geführt. Ein separater Artikelname wird nicht erfasst.

## Funktionen
- Barcode-Scan über Smartphone-Kamera (iOS und Android, Browser)
- Erkennung u. a. von EAN-8/13, Code 128 und QR (html5-qrcode)
- Unbekannte Kennungen werden beim ersten Scan mit Standortauswahl aufgenommen
- Manuelle Eingabe von Barcode-Kennungen und Suche
- Ein- und Ausbuchungen mit Zeitstempel und optionaler Notiz
- Standortauswahl beim Einbuchen: HLF-T, HLF-B, TLF16/25, DLK, GWA oder Lager
- Aktueller bzw. letzter bekannter Standort in Inventarliste und Bewegungshistorie
- Bewegungs-Historie pro Artikel
- SQLite-Datenbank mit persistentem Docker-Volume
- Optionaler Passwortschutz

## Docker Compose
    cp .env.example .env
    # .env bearbeiten: APP_PASSWORD und SECRET_KEY setzen
    docker compose up -d --build

Der Container nutzt das Standard-Bridge-Netzwerk von Docker. Anschließend unter http://SERVER-IP:7095 erreichbar (Host-Port 7095 → Container-Port 8080). Die Datenbank liegt persistent im Docker-Volume fw_inventory_data. Das Volume bleibt bei einem Container-Neustart und beim Neuerstellen des Containers erhalten. Vor Updates das Volume sichern.

## Umgebungsvariablen
- APP_PASSWORD: gemeinsames Zugangspasswort. Für produktiven Betrieb unbedingt setzen.
- SECRET_KEY: zufälliger, geheimer Flask-Session-Schlüssel. Unbedingt ändern.
- DATABASE_PATH: Datenbankpfad; Standard im Container /app/data/inventory.db.
- COOKIE_SECURE: auf 1 setzen, wenn ausschließlich HTTPS verwendet wird.

Schlüssel erzeugen: openssl rand -hex 32

## Kamera / HTTPS
Browser erlauben Kamerazugriff nur in einem sicheren Kontext (HTTPS; localhost ist eine Ausnahme). Für die Nutzung per iPhone oder Android daher über einen HTTPS-Reverse-Proxy bereitstellen. Die Scanner-Bibliothek wird aktuell von unpkg.com geladen; für vollständig offlinefähigen Betrieb kann sie lokal eingebunden werden.

## Hinweise
- Ohne APP_PASSWORD ist die Anwendung im vertrauenswürdigen internen Netz ohne Anmeldung erreichbar.
- Das Passwort ist ein gemeinsames App-Passwort, keine individuelle Benutzerverwaltung.
- Vor Updates die Datei data/inventory.db sichern.
- Kein revisionssicheres Lager- oder Geräteprüfsystem.
