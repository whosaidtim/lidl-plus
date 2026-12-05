# Lidl-eBons herunterladen (Testskript)

Ein einzelnes Python-3-Skript, das mit deinen Lidl-Zugangsdaten die digitalen Kassenbons aus
`https://www.lidl.de/mre/purchase-history` lädt. Kein venv, kein Selenium – nur
`requests` + `websocket-client` und eine lokale Chrome-Installation.

## Voraussetzungen

- `python3` (systemweit)
- Google Chrome (Pfad wird automatisch gesucht, alternativ `--chrome /pfad/zu/chrome`)
- Pakete (auf diesem System bereits installiert):

```bash
python3 -m pip install --break-system-packages requests websocket-client beautifulsoup4
```

## Schnellstart

```bash
export LIDL_EMAIL="deine@mail.de"
export LIDL_PASSWORD="dein-passwort"

# 1) Nur prüfen, ob Login + API funktionieren
python3 lidl_bon_fetch.py --check

# 2) Die ersten 3 Bons herunterladen
python3 lidl_bon_fetch.py --limit 3

# 3) Alle Bons (mit HTML-Druck) herunterladen
python3 lidl_bon_fetch.py --only-html
```

Beim ersten Lauf öffnet sich im Hintergrund ein Chrome-Profil in `.chrome-profile`.
Dort bleibt die Session erhalten – weitere Läufe springen den Login.

## Direkte Bon-Links (wie dein Beispiel)

Wenn du schon konkrete `purchase-detail`-URLs mit `?t=...` hast:

```bash
python3 lidl_bon_fetch.py \
  --url 'https://www.lidl.de/mre/purchase-detail?client_id=GermanyEcommerceClient&country_code=de&language=de-DE&t=DEIN_TOKEN'
```

Die gerenderten Seiten werden als `.html` und `.txt` unter `bons/single/` gespeichert.

## Optionen

| Option | Bedeutung |
|---|---|
| `--email`, `--password` | Zugangsdaten (besser: Env-Variablen `LIDL_EMAIL` / `LIDL_PASSWORD`) |
| `--out DIR` | Ausgabeordner (default `bons`) |
| `--profile DIR` | Chrome-Profil (default `.chrome-profile`) |
| `--headful` | Chromefenster anzeigen – nötig bei CAPTCHA/Google-/Apple-Login |
| `--limit N` | Nur die ersten N Bons laden |
| `--only-html` | Nur Bons mit digitalem HTML-Bon |
| `--check` | Nur Login + API-Test |
| `--url URL` | Direkte purchase-detail-URL(s), mehrfach angebbar |
| `--chrome PATH` | Chrome-Binary explizit angeben |

Falls Lidl einen Bestätigungscode per E-Mail/SMS verlangt, fragt das Skript in der Konsole
danach. Falls eine CAPTCHA- oder Google/Apple-Abfrage kommt: mit `--headful` starten und
im sichtbaren Fenster selbst anmelden; das Profil speichert die Session danach.

## Ausgabe

```
bons/
├── tickets.json              # Rohliste aller Einkäufe aus der API
└── receipts/
    ├── <id>.json             # komplette API-Antwort je Bon
    ├── <id>.html             # gedruckter Kassenbon (falls vorhanden)
    └── <id>.txt              # daraus extrahierter Text
```

Bei Fehlern wird die letzte Login-Seite nach `bons/debug/login_failed.html` geschrieben.

## Technischer Ablauf

1. Chrome wird per DevTools-Protokoll gesteuert (kein chromedriver nötig).
2. Login auf `accounts.lidl.com`: E-Mail → Passwort → ggf. OTP.
3. Die Browser-Cookies werden in eine `requests.Session` übernommen.
4. Daten kommen aus `GET /mre/api/v1/tickets?country=DE&page=N` und
   `GET /mre/api/v1/tickets/<id>?country=DE&languageCode=de-DE`.

Hinweis: Das ist ein inoffizielles Testskript für den Zugriff auf die **eigenen** Daten.
Die internen Endpunkte können sich jederzeit ändern. Bitte die Nutzungsbedingungen von Lidl
beachten und nicht mit fremden Zugangsdaten verwenden.
