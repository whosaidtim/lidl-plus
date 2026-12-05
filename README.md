# Lidl eBons

<img src="docs/00-hero.png" alt="Lidl eBons" width="800">

Lädt die digitalen Kassenbons aus deinem Lidl-Konto und speichert sie lokal – als PDF, JSON, HTML oder TXT.

## Start

```bash
git clone https://github.com/whosaidtim/lidl-plus.git
cd lidl-plus
python3 lidl_bon_fetch.py
```

Beim ersten Start `Erste Einrichtung → Account einrichten` wählen. Speicherort und
Exportformat sind schon voreingestellt (`~/Downloads`, PDF). Danach läuft der Abruf
ohne Browserfenster.

## Ansichten

<p align="center"><img src="docs/01-menu.png" alt="Hauptmenü" width="760"></p>

<p align="center"><img src="docs/02-setup.png" alt="Erste Einrichtung" width="760"></p>

<p align="center"><img src="docs/03-fetch.png" alt="Kassenbons abrufen" width="760"></p>

<p align="center"><img src="docs/04-pdf.png" alt="Exportierter Kassenbon" width="760"></p>

## Weiterlesen

- [Einrichtung und Bedienung](docs/ANLEITUNG.md)
- [Session und Login](docs/ANLEITUNG.md#session-und-login)
- [Exportformate und PDF](docs/ANLEITUNG.md#exportformate)
- [Kommandozeile](docs/ANLEITUNG.md#kommandozeile)
