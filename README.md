<div align="center">

# 🧾 Lidl eBons

![Python](https://img.shields.io/badge/python-3.13-blue?logo=python&logoColor=white)
![Chrome](https://img.shields.io/badge/browser-Chrome-yellow?logo=googlechrome&logoColor=white)
![License](https://img.shields.io/badge/license-personal--use-lightgrey)
![Status](https://img.shields.io/badge/status-public-green)

<img src="docs/00-hero.png" alt="Lidl eBons – digitale Kassenbons automatisch herunterladen" width="900">

**Das macht das Skript:** Es meldet sich einmal mit deinem Lidl-Konto an, liest deine
gesamte Bon-Historie aus und speichert jeden digitalen Kassenbon lokal – auf Wunsch als
PDF mit eingebetteten Daten. Die Anmeldung erfolgt über ein kleines Menü; danach bleibt
die Session gespeichert und der Abruf läuft **ohne Browserfenster** im Hintergrund.
Der tatsächliche Betrag wird aus dem Bon gelesen, und „Neue Kassenbons" lädt nur die
noch nicht vorhandenen Bons.

</div>

---

Ein einzelnes Python-3-Skript mit interaktivem Menü, das deine digitalen Kassenbons aus
`https://www.lidl.de/mre/purchase-history` lädt. Kein venv, kein Selenium – nur
`requests`, `websocket-client`, `keyring`, `reportlab` und `pypdf` plus eine lokale
Chrome-Installation.

> ⚠️ Inoffizielles Tool für den Zugriff auf **die eigenen** Daten. Die internen Endpunkte
> können sich jederzeit ändern. Bitte die Nutzungsbedingungen von Lidl beachten.

---

## ✨ Features

- 🧭 **Geführtes Setup** – Account, Speicherort und Export-Format in wenigen Schritten
- 🔐 **Zugangsdaten sicher gespeichert** – E-Mail in `config.json` (chmod 600), Passwort im System-Keyring
- 🤫 **Silent** – nach dem ersten Login wird **kein Browserfenster** mehr geöffnet
- ♻️ **Session-Wiederverwendung** – nur bei Ablauf (HTTP 401/403) folgt ein erneuter, headless Login
- 💶 **Echter Betrag** – wird aus dem gedruckten Bon gelesen (die API liefert oft `0`)
- 📄 **PDF-Export** mit eingebetteter `factur-x.xml` (ZUGFeRD-artig)
- ⚙️ **Wahlweise** PDF, JSON, HTML oder TXT
- 🆕 **„Neue Bons"** – überspringt bereits vorhandene Kassenbons

---

## 📸 Screenshots

<table>
  <tr>
    <td width="50%" align="center"><b>Hauptmenü</b><br><img src="docs/01-menu.png" alt="Hauptmenü"></td>
    <td width="50%" align="center"><b>Erste Einrichtung</b><br><img src="docs/02-setup.png" alt="Erste Einrichtung"></td>
  </tr>
  <tr>
    <td width="50%" align="center"><b>Abruf (PDF)</b><br><img src="docs/03-fetch.png" alt="Kassenbons abrufen"></td>
    <td width="50%" align="center"><b>Exportierter Bon</b><br><img src="docs/04-pdf.png" alt="Exportierter Kassenbon als PDF"></td>
  </tr>
</table>

---

## 🚀 Schnellstart

```bash
git clone https://github.com/whosaidtim/lidl-plus.git
cd lidl-plus
python3 lidl_bon_fetch.py
```

**Voraussetzungen:** `python3`, Google Chrome und folgende Pakete (auf dem Entwicklungssystem bereits installiert):

```bash
python3 -m pip install --break-system-packages \
  requests websocket-client beautifulsoup4 keyring reportlab pypdf
```

Beim ersten Start genügt **„Erste Einrichtung → Account einrichten"**. Speicherort und
Export-Format haben sinnvolle Defaults (`~/Downloads` und PDF) und können optional
angepasst werden.

```text
1) Erste Einrichtung
2) Alle Kassenbons abrufen
3) Neue Kassenbons abrufen
0) Beenden
```

| Menüpunkt | Verhalten |
|---|---|
| **Erste Einrichtung → 1) Account** | E-Mail + Passwort (Input wird verborgen), Passwort kommt in den System-Keyring |
| **Erste Einrichtung → 2) Speicherort** | Freier Pfad; Enter übernimmt den Downloadordner |
| **Erste Einrichtung → 3) Export-Format** | **PDF (Standard)**, JSON, HTML oder TXT |
| **Alle Kassenbons abrufen** | Lädt die komplette Historie neu |
| **Neue Kassenbons abrufen** | Überspringt Bons, die lokal schon als `<id>.*` vorhanden sind |

---

## 🤫 Session & Login

Nach dem ersten Login werden die Browser-Cookies in
`~/.config/lidl-plus/session.json` gespeichert (`chmod 600`). Bei jedem Start:

```text
Session gültig  →  kein Browser, direkter API-Abruf
Session abgelaufen (401/403)  →  headless Chrome, neuer Login, Cookies gespeichert
```

Ein Browserfenster siehst du normalerweise **nie**. Nur wenn Lidl eine CAPTCHA- oder
Google-/Apple-Abfrage verlangt, kannst du vorübergehend
`~/.config/lidl-plus/config.json` um `"headful": true` ergänzen (oder CLI `--headful`).

Falls ein Bestätigungscode per E-Mail/SMS nötig ist, fragt das Skript in der Konsole danach.

---

## 💶 Beträge

Die API liefert bei vielen Bons `totalAmount = 0`. Das Skript liest den tatsächlichen
Betrag daher aus dem gedruckten Bon (`zu zahlen` / `Betrag` / `Summe`) und zeigt ihn
beim Abruf an – im Beispiel-Screenshot `4,96 EUR`.

---

## 📄 PDF / ZUGFeRD

Beim Exportformat **PDF** wird der Bon mit `reportlab` als monospace-formatierte PDF
gerendert und mit `pypdf` eine `factur-x.xml` eingebettet. Darin stehen Document-ID,
Datum, Verkäufer/Filiale, Gesamtbetrag und die erkannten Artikel – im Stil eines
ZUGFeRD/Factur-X-Basic-Dokuments.

> **Hinweis:** Das ist eine pragmatische Umsetzung („PDF mit eingebetteten Daten"),
> **keine offiziell zertifizierte ZUGFeRD-Rechnung**.

Ein Beispiel liegt unter [`docs/demo-receipt.pdf`](docs/demo-receipt.pdf) (synthetische Daten).

---

## 🛠 Klassische CLI

Sobald Argumente übergeben werden, läuft das Skript ohne Menü:

```bash
export LIDL_EMAIL="deine@mail.de"
export LIDL_PASSWORD="dein-passwort"

python3 lidl_bon_fetch.py --check        # nur Login + API prüfen
python3 lidl_bon_fetch.py --limit 3      # erste 3 Bons laden
python3 lidl_bon_fetch.py --format pdf   # nur PDFs
python3 lidl_bon_fetch.py --only-html    # nur Bons mit digitalem Bon
```

| Option | Bedeutung |
|---|---|
| `--email`, `--password` | Zugangsdaten (besser: Env `LIDL_EMAIL` / `LIDL_PASSWORD`) |
| `--out DIR` | Ausgabeordner (CLI-Default `bons`) |
| `--profile DIR` | Chrome-Profil |
| `--headful` | Nur im Notfall: Browserfenster anzeigen |
| `--limit N` | Nur die ersten N Bons laden |
| `--only-html` | Nur Bons mit digitalem HTML-Bon |
| `--format {pdf,json,html,txt}` | Exportformat; ohne Angabe JSON+HTML+TXT |
| `--check` | Nur Login + API-Test |
| `--url URL` | Direkte `purchase-detail`-URL(s), mehrfach angebbar |
| `--chrome PATH` | Chrome-Binary explizit angeben |

Direkte Bon-Links (wie der Beispiel-Link mit `?t=...`) werden unter
`<Ausgabeordner>/single/` gespeichert.

---

## 📂 Ausgabe

```text
<Speicherort>/
├── tickets.json              # Rohliste aller Einkäufe aus der API
└── receipts/
    ├── <id>.pdf              # Standard: Bon-PDF mit factur-x.xml
    ├── <id>.json             # komplette API-Antwort
    ├── <id>.html             # gedruckter Kassenbon
    └── <id>.txt              # daraus extrahierter Text
```

Je nach gewähltem Format wird nur die passende Datei geschrieben. Bei Fehlern landet
die letzte Login-Seite in `<Speicherort>/debug/login_failed.html`.

---

## ⚙️ Technischer Ablauf

1. Chrome wird über das **Chrome DevTools Protocol** gesteuert – kein chromedriver nötig.
2. Login auf `accounts.lidl.com`: E-Mail → Passwort → ggf. OTP.
3. Die Browser-Cookies werden in eine `requests.Session` übernommen und lokal gespeichert.
4. Daten kommen aus `GET /mre/api/v1/tickets?country=DE&page=N` und
   `GET /mre/api/v1/tickets/<id>?country=DE&languageCode=de-DE`.

---

<div align="center">

Made for private use · Keine Verbindung zu Lidl

</div>
