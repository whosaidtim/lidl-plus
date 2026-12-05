# Lidl-eBons herunterladen

Ein einzelnes Python-3-Skript mit **geführtem Menü**, das mit deinen Lidl-Zugangsdaten die
digitalen Kassenbons aus `https://www.lidl.de/mre/purchase-history` lädt. Kein venv,
kein Selenium – nur `requests`, `websocket-client`, `keyring`, `reportlab` und `pypdf`
sowie eine lokale Chrome-Installation.

## Voraussetzungen

- `python3` (systemweit)
- Google Chrome (Pfad wird automatisch gesucht)
- Pakete (auf diesem System bereits installiert):

```bash
python3 -m pip install --break-system-packages \
  requests websocket-client beautifulsoup4 keyring reportlab pypdf
```

## Start (geführt)

```bash
python3 lidl_bon_fetch.py
```

 Menü:

```
1) Erste Einrichtung
2) Alle Kassenbons abrufen
3) Neue Kassenbons abrufen
0) Beenden
```

**Erste Einrichtung**

- `1) Account einrichten` – E-Mail und Passwort. E-Mail liegt in
  `~/.config/lidl-plus/config.json` (chmod 600), das Passwort im **System-Keyring**.
  Falls kein Keyring verfügbar ist, wird es mit chmod 600 in der config gespeichert
  (mit Warnhinweis). **Das ist der einzige Schritt, der zwingend nötig ist.**
- `2) Speicherort für eBons festlegen` – optional. Ohne Einstellung wird automatisch
  der Downloadordner (`~/Downloads`, bzw. XDG-Downloadordner) verwendet.
- `3) Export-Format wählen` – optional. Zur Auswahl: **PDF (Standard)**, JSON, HTML, TXT.

Der erste Abruf übernimmt die Default-Einstellungen automatisch und speichert sie.

**Alle Kassenbons abrufen** lädt die komplette Historie neu. **Neue Kassenbons abrufen**
überspringt Bons, die lokal schon in irgendeinem Format als `<id>.*` vorhanden sind.

## Session & Login (silent)

Nach dem ersten Login werden die Browser-Cookies in
`~/.config/lidl-plus/session.json` gespeichert (chmod 600). Bei jedem weiteren Start
wird zuerst die API mit diesen Cookies geprüft:

- **Session gültig:** Es wird **gar kein Browser gestartet** – der Abruf läuft komplett
  still im Hintergrund.
- **Session abgelaufen (401/403):** Es wird **headless** (ohne Fenster) Chrome gestartet
  und erneut angemeldet; danach werden die Cookies wieder gespeichert.

Falls Lidl einen Bestätigungscode per E-Mail/SMS verlangt, fragt das Skript in der Konsole
danach. Nur falls eine CAPTCHA- oder Google-/Apple-Abfrage kommt, kannst du in
`~/.config/lidl-plus/config.json` vorübergehend `"headful": true` setzen, um das
Browserfenster zu sehen. Standard ist immer headless. Zusätzlich bleibt ein Chrome-Profil
unter `~/.local/share/lidl-plus/chrome-profile` erhalten.

## Beträge

Die API liefert bei vielen Bons `totalAmount = 0`. Das Skript liest den tatsächlichen
Betrag daher aus dem gedruckten Bon (`zu zahlen` / `Betrag` / `Summe`) und zeigt ihn
beim Abruf an. Für den PDF-Export wird er zusätzlich in die eingebettete XML übernommen.

## PDF / ZUGFeRD

Beim Exportformat **PDF** wird der Bon mit `reportlab` als monospace-formatierte PDF
gerendert und mit `pypdf` eine `factur-x.xml` eingebettet. Die XML enthält Document-ID,
Datum, Verkäufer/Filiale, Gesamtbetrag und die erkannten Artikel – im Stil eines
ZUGFeRD/Factur-X-Basic-Dokuments. **Hinweis:** Das ist eine pragmatische Umsetzung
(„PDF mit eingebetteten Daten"), keine offiziell zertifizierte ZUGFeRD-Rechnung.

## Klassische CLI (Expertenmodus)

Sobald Argumente übergeben werden, läuft das Skript ohne Menü:

```bash
export LIDL_EMAIL="deine@mail.de"
export LIDL_PASSWORD="dein-passwort"

python3 lidl_bon_fetch.py --check      # nur Login + API prüfen
python3 lidl_bon_fetch.py --limit 3    # erste 3 Bons laden
python3 lidl_bon_fetch.py --format pdf # nur PDFs
python3 lidl_bon_fetch.py --only-html  # nur Bons mit digitalem Bon
```

| Option | Bedeutung |
|---|---|
| `--email`, `--password` | Zugangsdaten (besser: Env-Variablen `LIDL_EMAIL` / `LIDL_PASSWORD`) |
| `--out DIR` | Ausgabeordner (default `bons`) |
| `--profile DIR` | Chrome-Profil (default `.chrome-profile`) |
| `--headful` | Nur im Notfall: Browserfenster anzeigen |
| `--limit N` | Nur die ersten N Bons laden |
| `--only-html` | Nur Bons mit digitalem HTML-Bon |
| `--format {pdf,json,html,txt}` | Exportformat; ohne Angabe JSON+HTML+TXT |
| `--check` | Nur Login + API-Test |
| `--url URL` | Direkte purchase-detail-URL(s), mehrfach angebbar |
| `--chrome PATH` | Chrome-Binary explizit angeben |

## Direkte Bon-Links (wie dein Beispiel)

```bash
python3 lidl_bon_fetch.py \
  --url 'https://www.lidl.de/mre/purchase-detail?client_id=GermanyEcommerceClient&country_code=de&language=de-DE&t=DEIN_TOKEN'
```

Die gerenderten Seiten werden unter `<Ausgabeordner>/single/` gespeichert.

## Ausgabe

```
<Speicherort>/
├── tickets.json              # Rohliste aller Einkäufe aus der API
└── receipts/
    ├── <id>.pdf              # Standard: Bon-PDF mit factur-x.xml
    ├── <id>.json             # komplette API-Antwort
    ├── <id>.html             # gedruckter Kassenbon
    └── <id>.txt              # daraus extrahierter Text
```

Je nach gewähltem Format wird nur die passende Datei geschrieben. Bei Fehlern landet die
letzte Login-Seite in `<Speicherort>/debug/login_failed.html`.

## Technischer Ablauf

1. Chrome wird per DevTools-Protokoll gesteuert (kein chromedriver nötig).
2. Login auf `accounts.lidl.com`: E-Mail → Passwort → ggf. OTP.
3. Die Browser-Cookies werden in eine `requests.Session` übernommen.
4. Daten kommen aus `GET /mre/api/v1/tickets?country=DE&page=N` und
   `GET /mre/api/v1/tickets/<id>?country=DE&languageCode=de-DE`.

Hinweis: Das ist ein inoffizielles Skript für den Zugriff auf die **eigenen** Daten.
Die internen Endpunkte können sich jederzeit ändern. Bitte die Nutzungsbedingungen von Lidl
beachten und nicht mit fremden Zugangsdaten verwenden.
