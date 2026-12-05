# Lidl-eBons herunterladen

Ein einzelnes Python-3-Skript mit **geführtem Menü**, das mit deinen Lidl-Zugangsdaten die
digitalen Kassenbons aus `https://www.lidl.de/mre/purchase-history` lädt. Kein venv,
kein Selenium – nur `requests` + `websocket-client` + `keyring` und eine lokale Chrome-Installation.

## Voraussetzungen

- `python3` (systemweit)
- Google Chrome (Pfad wird automatisch gesucht)
- Pakete (auf diesem System bereits installiert):

```bash
python3 -m pip install --break-system-packages requests websocket-client beautifulsoup4 keyring
```

## Start (geführt)

```bash
python3 lidl_bon_fetch.py
```

Du bekommst folgendes Menü:

```
1) Erste Einrichtung
2) Alle Kassenbons abrufen
3) Neue Kassenbons abrufen
0) Beenden
```

**Erste Einrichtung**

- `1) Account einrichten` – E-Mail und Passwort eingeben. Die E-Mail landet in
  `~/.config/lidl-plus/config.json` (chmod 600), das Passwort im **System-Keyring**.
  Falls kein Keyring verfügbar ist, wird es mit chmod 600 in der config gespeichert
  (mit Warnhinweis).
- `2) Speicherort für eBons festlegen` – freier Dateipfad; mit Enter übernimmst du den
  Standard `/home/<user>/Downloads` (bzw. den XDG-Downloadordner).

**Alle Kassenbons abrufen** lädt die komplette Historie erneut und überschreibt vorhandene
Dateien. **Neue Kassenbons abrufen** überspringt Bons, die lokal schon als `<id>.json`
vorliegen.

Beim ersten Abruf öffnet sich Chrome (sichtbar, falls ein Display vorhanden ist – sonst
headless). Die Session bleibt in `~/.local/share/lidl-plus/chrome-profile` erhalten,
sodass spätere Läufe meist ohne erneuten Login auskommen. Falls Lidl einen
Bestätigungscode per E-Mail/SMS verlangt, fragt das Skript in der Konsole danach.
Bei CAPTCHA oder Google-/Apple-Login einfach im sichtbaren Fenster anmelden.

## Klassische CLI (Expertenmodus)

Sobald Argumente übergeben werden, läuft das Skript ohne Menü:

```bash
export LIDL_EMAIL="deine@mail.de"
export LIDL_PASSWORD="dein-passwort"

python3 lidl_bon_fetch.py --check      # nur Login + API prüfen
python3 lidl_bon_fetch.py --limit 3    # erste 3 Bons laden
python3 lidl_bon_fetch.py --only-html  # alle Bons mit digitalem Bon
```

| Option | Bedeutung |
|---|---|
| `--email`, `--password` | Zugangsdaten (besser: Env-Variablen `LIDL_EMAIL` / `LIDL_PASSWORD`) |
| `--out DIR` | Ausgabeordner (default `bons`) |
| `--profile DIR` | Chrome-Profil (default `.chrome-profile`) |
| `--headful` | Chromefenster anzeigen |
| `--limit N` | Nur die ersten N Bons laden |
| `--only-html` | Nur Bons mit digitalem HTML-Bon |
| `--check` | Nur Login + API-Test |
| `--url URL` | Direkte purchase-detail-URL(s), mehrfach angebbar |
| `--chrome PATH` | Chrome-Binary explizit angeben |

## Direkte Bon-Links (wie dein Beispiel)

```bash
python3 lidl_bon_fetch.py \
  --url 'https://www.lidl.de/mre/purchase-detail?client_id=GermanyEcommerceClient&country_code=de&language=de-DE&t=DEIN_TOKEN'
```

Die gerenderten Seiten werden als `.html` und `.txt` unter `<Ausgabeordner>/single/`
gespeichert.

## Ausgabe

```
<Speicherort>/
├── tickets.json              # Rohliste aller Einkäufe aus der API
└── receipts/
    ├── <id>.json             # komplette API-Antwort je Bon
    ├── <id>.html             # gedruckter Kassenbon (falls vorhanden)
    └── <id>.txt              # daraus extrahierter Text
```

Bei Fehlern wird die letzte Login-Seite nach `<Speicherort>/debug/login_failed.html`
geschrieben.

## Technischer Ablauf

1. Chrome wird per DevTools-Protokoll gesteuert (kein chromedriver nötig).
2. Login auf `accounts.lidl.com`: E-Mail → Passwort → ggf. OTP.
3. Die Browser-Cookies werden in eine `requests.Session` übernommen.
4. Daten kommen aus `GET /mre/api/v1/tickets?country=DE&page=N` und
   `GET /mre/api/v1/tickets/<id>?country=DE&languageCode=de-DE`.

Hinweis: Das ist ein inoffizielles Skript für den Zugriff auf die **eigenen** Daten.
Die internen Endpunkte können sich jederzeit ändern. Bitte die Nutzungsbedingungen von Lidl
beachten und nicht mit fremden Zugangsdaten verwenden.
