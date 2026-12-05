# Anleitung

## Voraussetzungen

- Python 3 und Google Chrome
- Folgende Pakete (auf dem Entwicklungssystem bereits installiert):

```bash
python3 -m pip install --break-system-packages \
  requests websocket-client beautifulsoup4 keyring reportlab pypdf
```

Kein virtuelles Environment, kein Selenium und kein chromedriver nötig.

## Erste Einrichtung

```bash
python3 lidl_bon_fetch.py
```

Im Menü `1) Erste Einrichtung` öffnen:

1. **Account einrichten** – E-Mail und Passwort. Die E-Mail steht in
   `~/.config/lidl-plus/config.json` (nur für dich lesbar), das Passwort im
   System-Keyring. Wenn kein Keyring geht, landet das Passwort ebenfalls in der
   Config-Datei – mit einem Hinweis.
2. **Speicherort** – optional. Ohne Einstellung wird der Downloadordner benutzt.
3. **Export-Format** – optional. Standard ist PDF, alternativ JSON, HTML oder TXT.

Nur Schritt 1 ist zwingend. Der erste Abruf übernimmt die Defaults und speichert sie.

## Abruf

- **Alle Kassenbons abrufen** lädt die ganze Historie neu.
- **Neue Kassenbons abrufen** überspringt Bons, die lokal schon als `<id>.*` liegen.

## Session und Login

Nach dem Login werden die Cookies in `~/.config/lidl-plus/session.json` gespeichert
(chmod 600). Bei jedem Start wird die API damit geprüft:

- Session gültig: kein Browser, der Abruf läuft direkt.
- Session abgelaufen (401/403): Chrome startet headless, meldet sich neu an und
  speichert die Cookies erneut.

Ein Browserfenster siehst du im Normalbetrieb nicht. Falls Lidl eine CAPTCHA- oder
Google-/Apple-Anmeldung verlangt, kannst du in `config.json` vorübergehend
`"headful": true` setzen oder beim CLI `--headful` verwenden. Bei einem
Bestätigungscode fragt das Skript in der Konsole nach.

Das Chrome-Profil liegt unter `~/.local/share/lidl-plus/chrome-profile`.

## Exportformate

**PDF** ist der Standard. Der Bon wird mit `reportlab` als Monospace-PDF geschrieben;
`pypdf` bettet eine `factur-x.xml` ein mit Belegnummer, Datum, Filiale, Betrag und
Artikeln. Das ist eine einfache ZUGFeRD-Umsetzung – PDF mit eingebetteten Daten,
keine zertifizierte Rechnung. Ein Beispiel liegt in `docs/demo-receipt.pdf`.

Bei **JSON**, **HTML** und **TXT** wird nur die jeweilige Datei geschrieben.

## Beträge

Die API meldet bei vielen Bons `totalAmount = 0`. Das Skript liest den Betrag aus dem
gedruckten Bon (`zu zahlen`, `Betrag` oder `Summe`) und zeigt ihn beim Abruf an.

## Kommandozeile

Mit Argumenten läuft das Skript ohne Menü:

```bash
export LIDL_EMAIL="deine@mail.de"
export LIDL_PASSWORD="dein-passwort"

python3 lidl_bon_fetch.py --check
python3 lidl_bon_fetch.py --limit 3
python3 lidl_bon_fetch.py --format pdf
```

| Option | Bedeutung |
|---|---|
| `--email`, `--password` | Zugangsdaten (sonst Env `LIDL_EMAIL` / `LIDL_PASSWORD`) |
| `--out DIR` | Ausgabeordner (Standard `bons`) |
| `--profile DIR` | Chrome-Profil |
| `--headful` | Browserfenster zeigen, falls nötig |
| `--limit N` | Nur die ersten N Bons |
| `--only-html` | Nur Bons mit digitalem Bon |
| `--format {pdf,json,html,txt}` | Ohne Angabe: JSON+HTML+TXT |
| `--check` | Nur Login und API prüfen |
| `--url URL` | Direkte Bon-URL, mehrfach angebbar |
| `--chrome PATH` | Chrome-Pfad angeben |

Direkte `purchase-detail`-Links landen unter `<Ausgabeordner>/single/`.

## Ausgabe

```text
<Speicherort>/
├── tickets.json
└── receipts/
    ├── <id>.pdf
    ├── <id>.json
    ├── <id>.html
    └── <id>.txt
```

Je nach Format wird nur die passende Datei geschrieben. Wenn der Login scheitert,
liegt die letzte Seite in `<Speicherort>/debug/login_failed.html`.

## Technik

Die Browser-Steuerung läuft über das Chrome DevTools Protocol. Die Daten kommen von
`/mre/api/v1/tickets?country=DE&page=N` und
`/mre/api/v1/tickets/<id>?country=DE&languageCode=de-DE`.

Das Tool ist nicht von Lidl. Es ist für den Zugriff auf die eigenen Daten gedacht;
die Endpunkte können sich jederzeit ändern.
