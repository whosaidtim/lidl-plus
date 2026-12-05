#!/usr/bin/env python3
"""
Lade digitale Kassenbons (eBons) von lidl.de herunterladen.

Ablauf:
  1. Chrome starten (Headless oder sichtbar) und über Chrome DevTools Protocol steuern.
  2. Login auf accounts.lidl.com mit E-Mail/Passwort (OTP wird abgefragt, falls nötig).
  3. Danach die (vom Browser authentifizierten) Cookies übernehmen.
  4. Die JSON-API /mre/api/v1/tickets auslesen und jeden Bon als JSON + HTML + TXT speichern.

Kein venv, keine Selenium-Abhängigkeit: nur `requests` und `websocket-client`
(systemweit installiert: python3 -m pip install --break-system-packages websocket-client).
"""

from __future__ import annotations

import argparse
import getpass
import itertools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

try:
    import websocket
except ImportError:
    sys.exit(
        "Fehlendes Paket: websocket-client\n"
        "Installieren mit: python3 -m pip install --break-system-packages websocket-client"
    )

BASE = "https://www.lidl.de"
HISTORY_URL = BASE + "/mre/purchase-history"
TICKETS_API = BASE + "/mre/api/v1/tickets"
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)
COUNTRY = "DE"
LANGUAGE = "de-DE"

CONFIG_DIR = Path.home() / ".config" / "lidl-plus"
CONFIG_FILE = CONFIG_DIR / "config.json"
SESSION_FILE = CONFIG_DIR / "session.json"
KEYRING_SERVICE = "lidl-plus"
DEFAULT_PROFILE = Path.home() / ".local" / "share" / "lidl-plus" / "chrome-profile"


# --------------------------------------------------------------------------- #
# Chrome DevTools Protocol (minimal, nur das was wir brauchen)
# --------------------------------------------------------------------------- #
class CDP:
    def __init__(self, ws_url: str):
        self.ws = websocket.create_connection(ws_url, timeout=30)
        self._ids = itertools.count(1)

    def call(self, method: str, params: dict | None = None, timeout: int = 30) -> dict:
        cid = next(self._ids)
        self.ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == cid:
                return msg
            # Events (Network.*, Log.*) einfach verwerfen
        raise TimeoutError(f"CDP-Timeout bei {method}")

    def ev(self, expr: str) -> Any:
        """JavaScript im Browser ausführen und Ergebnis zurückgeben."""
        try:
            r = self.call(
                "Runtime.evaluate",
                {"expression": expr, "returnByValue": True},
                timeout=10,
            )
        except Exception:
            return None
        res = r.get("result", {})
        if "exceptionDetails" in res:
            return None
        return res.get("result", {}).get("value")

    def wait_for(self, expr: str, timeout: float = 30, interval: float = 0.4) -> Any:
        deadline = time.time() + timeout
        while time.time() < deadline:
            value = self.ev(expr)
            if value:
                return value
            time.sleep(interval)
        return None

    def url(self) -> str:
        return str(self.ev("location.href") or "")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def find_chrome() -> str:
    candidates = [
        os.environ.get("CHROME_PATH", ""),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        str(Path.home() / ".local" / "bin" / "google-chrome"),
        "/usr/bin/google-chrome",
    ]
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return str(path)
    sys.exit("Chrome nicht gefunden. Pfad mit --chrome / CHROME_PATH angeben.")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_chrome(chrome: str, profile: Path, headful: bool, port: int) -> subprocess.Popen:
    args = [chrome, f"--remote-debugging-port={port}", f"--user-data-dir={profile}"]
    if not headful:
        args += ["--headless=new", "--disable-gpu"]
    args += [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--window-size=1280,900",
        "--no-first-run",
        "--no-default-browser-check",
        "about:blank",
    ]
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def connect_chrome(port: int, timeout: float = 30) -> CDP:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            targets = requests.get(
                f"http://127.0.0.1:{port}/json/list", timeout=2
            ).json()
            pages = [t for t in targets if t.get("type") == "page"]
            if pages:
                return CDP(pages[0]["webSocketDebuggerUrl"])
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError("Chrome-DevTools-Port nicht erreichbar.")


# --------------------------------------------------------------------------- #
# Login
# --------------------------------------------------------------------------- #
VISIBLE = "e.getClientRects().length > 0"

JS_EMAIL = f"!!Array.from(document.querySelectorAll('input')).find(e => e.type==='email' && {VISIBLE})"
JS_PASSWORD = f"!!Array.from(document.querySelectorAll('input')).find(e => e.type==='password' && {VISIBLE})"
JS_OTP = f"""!!Array.from(document.querySelectorAll('input')).find(e =>
    {VISIBLE} && (
      (e.getAttribute('autocomplete')||'').includes('one-time-code') ||
      /verification|otp|code/i.test((e.getAttribute('name')||'')+' '+(e.getAttribute('data-testid')||''))
    ))"""

JS_FILL_TEMPLATE = """(function(sel, value){
  const e = document.querySelector(sel);
  if (!e) return false;
  const proto = e.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype
                                          : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(e, value);
  e.dispatchEvent(new Event('input',  {bubbles:true}));
  e.dispatchEvent(new Event('change', {bubbles:true}));
  return true;
})(__SEL__, __VALUE__)"""


def fill_js(selector: str, value: str) -> str:
    return JS_FILL_TEMPLATE.replace("__SEL__", json.dumps(selector)).replace(
        "__VALUE__", json.dumps(value)
    )

JS_SELECTOR = """(function(){
  const prefs = [
    '[data-testid=login-or-register-submit-button]',
    '[data-testid=button-primary]',
    'button[type=submit]'
  ];
  for (const s of prefs) {
    const e = document.querySelector(s);
    if (e) { e.click(); return s; }
  }
  const e = Array.from(document.querySelectorAll('button')).find(x =>
      !/google|apple/i.test(x.getAttribute('data-testid')||'') &&
      /^(weiter|anmelden|einloggen|login|bestätigen|fortfahren|verifizieren|submit|continue)$/i
        .test((x.innerText||'').trim()));
  if (e) { e.click(); return 'text:'+e.innerText.trim(); }
  return null;
})()"""

JS_BODY = "document.body ? document.body.innerText : ''"


def visible_password_selector(cdp: CDP) -> str | None:
    return cdp.ev(f"""(()=>{{
      const e = Array.from(document.querySelectorAll('input')).find(e => e.type==='password' && {VISIBLE});
      if (!e) return null;
      return e.id ? '#'+e.id : (e.name ? '[name="'+e.name+'"]' : 'input[type=password]');
    }})()""")


def visible_otp_selector(cdp: CDP) -> str | None:
    return cdp.ev(f"""(()=>{{
      const e = Array.from(document.querySelectorAll('input')).find(e =>
        {VISIBLE} && ((e.getAttribute('autocomplete')||'').includes('one-time-code') ||
        /verification|otp|code/i.test((e.getAttribute('name')||'')+' '+(e.getAttribute('data-testid')||''))));
      if (!e) return null;
      return e.id ? '#'+e.id : (e.getAttribute('data-testid') ? '[data-testid='+e.getAttribute('data-testid')+']' : 'input');
    }})()""")


def is_logged_in(url: str) -> bool:
    return "www.lidl.de" in url and "/mre/" in url and "accounts.lidl.com" not in url


def login(
    cdp: CDP,
    get_email: Callable[[], str],
    get_password: Callable[[], str],
    headful: bool,
    debug_dir: Path,
) -> bool:
    """True, wenn wir auf der Purchase-History gelandet sind."""
    print(f"[*] Öffne {HISTORY_URL} ...")
    cdp.call("Page.navigate", {"url": HISTORY_URL})
    cdp.call("Runtime.enable")

    deadline = time.time() + 180
    email_filled = password_filled = otp_filled = False
    email_tries = password_tries = 0
    next_email_try = next_password_try = next_trace = 0.0

    while time.time() < deadline:
        url = cdp.url()
        if time.time() >= next_trace:
            print(f"[.] URL: {url[:110]}", flush=True)
            next_trace = time.time() + 3
        if is_logged_in(url):
            print("[+] Login erkannt.")
            return True

        if "accounts.lidl.com" in url or "accounts.google.com" in url or "apple.com" in url:
            # Google/Apple-Login wurde ausgelöst -> nur manuell lösbar
            if "accounts.google.com" in url or "apple.com" in url:
                if not headful:
                    raise RuntimeError(
                        "Externer Login (Google/Apple) erkannt. Bitte mit --headful erneut starten."
                    )
                input("[?] Bitte im Browserfenster anmelden und dann Enter drücken ... ")
                cdp.call("Page.navigate", {"url": HISTORY_URL})
                continue

            # Cookie-Banner wegklicken
            cdp.ev("document.querySelector('[data-testid=cookie-banner-accept-btn]')?.click()")

            # 0) Registrierungsseite = E-Mail unbekannt (hat ebenfalls Passwortfelder!)
            if "/account/register" in url:
                raise RuntimeError(
                    "Die E-Mail ist bei Lidl nicht registriert (Weiterleitung zur Registrierung)."
                )

            # Fehlermeldung der Seite (z. B. falsches Passwort)
            if email_filled or password_filled or otp_filled:
                text = str(cdp.ev(JS_BODY) or "")
                if re.search(r"(falsch|ungültig|abgelaufen|gesperrt|fehlgeschlagen|"
                             r"nicht überein|erfolglos)", text, re.I):
                    raise RuntimeError("Login abgelehnt: " + " / ".join(text.splitlines()[:12]))

            # 1) E-Mail
            if cdp.ev(JS_EMAIL):
                if not email_filled:
                    ok = cdp.ev(fill_js("#input-email", get_email()))
                    print(f"[*] E-Mail eingetragen ({'ok' if ok else 'fehlgeschlagen'}).")
                    email_filled = True
                if email_tries < 3 and time.time() >= next_email_try:
                    cdp.ev(JS_SELECTOR)
                    email_tries += 1
                    next_email_try = time.time() + 3
                time.sleep(0.4)
                continue

            # 2) Passwort
            if cdp.ev(JS_PASSWORD):
                sel = visible_password_selector(cdp)
                if sel and not password_filled:
                    cdp.ev(fill_js(sel, get_password()))
                    print("[*] Passwort eingetragen.")
                    password_filled = True
                if password_tries < 3 and time.time() >= next_password_try:
                    cdp.ev(JS_SELECTOR)
                    password_tries += 1
                    next_password_try = time.time() + 3
                time.sleep(0.4)
                continue

            # 3) OTP / Verifizierungscode
            if cdp.ev(JS_OTP):
                sel = visible_otp_selector(cdp)
                if sel and not otp_filled:
                    code = input("[?] Bestätigungscode aus der E-Mail/SMS: ").strip()
                    cdp.ev(fill_js(sel, code))
                    cdp.ev(JS_SELECTOR)
                    otp_filled = True
                    time.sleep(2)
                continue

        time.sleep(0.5)

    debug_dir.mkdir(parents=True, exist_ok=True)
    html = str(cdp.ev("document.documentElement.outerHTML") or "")
    (debug_dir / "login_failed.html").write_text(html, encoding="utf-8")
    raise RuntimeError(
        f"Login nicht erfolgreich (Timeout). Letzte URL: {cdp.url()[:150]}\n"
        f"Debug: {debug_dir / 'login_failed.html'}"
    )


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def session_from_browser(cdp: CDP) -> requests.Session:
    cdp.call("Network.enable")
    cookies = cdp.call("Network.getAllCookies").get("result", {}).get("cookies", [])
    s = requests.Session()
    for c in cookies:
        kwargs = {"domain": c.get("domain", ""), "path": c.get("path", "/")}
        if c.get("secure"):
            kwargs["secure"] = True
        s.cookies.set(c["name"], c["value"], **kwargs)
    s.headers.update({
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "de-DE,de;q=0.9",
        "Referer": HISTORY_URL,
    })
    return s


def save_session(s: requests.Session) -> None:
    """Session-Cookies lokal speichern (chmod 600, nur für diesen User lesbar)."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    cookies = []
    for c in s.cookies:
        item = {
            "name": c.name,
            "value": c.value,
            "domain": c.domain,
            "path": c.path or "/",
            "secure": bool(c.secure),
        }
        if c.expires and c.expires > 0:
            item["expires"] = c.expires
        cookies.append(item)
    SESSION_FILE.write_text(json.dumps({
        "cookies": cookies,
        "saved_at": time.time(),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(SESSION_FILE, 0o600)


def load_session() -> requests.Session | None:
    if not SESSION_FILE.exists():
        return None
    try:
        data = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    s = requests.Session()
    for c in data.get("cookies", []):
        kwargs = {"domain": c.get("domain", ""), "path": c.get("path", "/")}
        if c.get("secure"):
            kwargs["secure"] = True
        if c.get("expires") and c["expires"] > 0:
            kwargs["expires"] = c["expires"]
        s.cookies.set(c["name"], c["value"], **kwargs)
    s.headers.update({
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "de-DE,de;q=0.9",
        "Referer": HISTORY_URL,
    })
    return s


def session_alive(s: requests.Session) -> bool:
    """Nur wenn die API antwortet, ist die Session noch gültig."""
    try:
        r = s.get(TICKETS_API, params={"country": COUNTRY, "page": 1}, timeout=15)
    except requests.RequestException:
        return False
    if r.status_code in (401, 403):
        return False
    try:
        r.raise_for_status()
        r.json()
    except (requests.RequestException, ValueError):
        return False
    return True


def set_browser_cookies(cdp: CDP, s: requests.Session) -> None:
    """Gespeicherte Session in einen frischen (headless) Browser übernehmen."""
    cdp.call("Network.enable")
    cookies = []
    for c in s.cookies:
        item = {
            "name": c.name,
            "value": c.value,
            "domain": c.domain,
            "path": c.path or "/",
            "secure": bool(c.secure),
        }
        if c.expires and c.expires > 0:
            item["expires"] = c.expires
        cookies.append(item)
    cdp.call("Network.setCookies", {"cookies": cookies})


def get_session(
    cfg: dict,
    get_email: Callable[[], str],
    get_password: Callable[[], str],
    headful: bool,
    debug_dir: Path,
    chrome_path: str | None = None,
) -> requests.Session:
    """Gespeicherte Session nutzen; nur bei Ablauf still im Headless-Chrome neu anmelden."""
    s = load_session()
    if s is not None and session_alive(s):
        print("[+] Gespeicherte Session gültig – kein Login nötig.")
        return s

    print("[*] Session fehlt oder abgelaufen – starte Login (ohne Browserfenster) ...")
    profile = Path(cfg.get("profile_dir") or DEFAULT_PROFILE)
    profile.mkdir(parents=True, exist_ok=True)
    port = free_port()
    proc = start_chrome(chrome_path or find_chrome(), profile, headful, port)
    try:
        cdp = connect_chrome(port)
        try:
            login(cdp, get_email, get_password, headful, debug_dir)
            s = session_from_browser(cdp)
        finally:
            cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    if not session_alive(s):
        raise RuntimeError("Login lief durch, aber die API ist weiterhin nicht autorisiert.")
    save_session(s)
    print("[+] Neue Session gespeichert.")
    return s


def fetch_tickets(s: requests.Session) -> list[dict]:
    tickets: list[dict] = []
    for page in range(1, 1000):
        r = s.get(TICKETS_API, params={"country": COUNTRY, "page": page}, timeout=25)
        if r.status_code == 401:
            raise RuntimeError("API liefert 401 – Session/Cookies nicht gültig.")
        r.raise_for_status()
        data = r.json()
        items = data if isinstance(data, list) else (data.get("items") if isinstance(data, dict) else None)
        if not isinstance(items, list) or not items:
            break
        tickets.extend(items)
        total = data.get("totalCount") if isinstance(data, dict) else None
        if total and len(tickets) >= int(total):
            break
        time.sleep(0.2)
    return tickets


def norm_ticket(t: dict) -> tuple[str | None, bool, dict]:
    d = t.get("ticket", t) if isinstance(t, dict) else {}
    if not isinstance(d, dict):
        return None, False, {}
    return d.get("id"), bool(d.get("isHtml")), d


def receipt_lines(html: str) -> list[str]:
    """Original zeilengetreue Bon-Texte (Spalten bleiben erhalten)."""
    if not html:
        return []
    if BeautifulSoup is not None:
        soup = BeautifulSoup(html, "html.parser")
        pre = soup.find("pre")
        raw = pre.get_text() if pre else soup.get_text("\n", strip=True)
    else:
        raw = re.sub(r"<[^>]+>", "", html)
    return [line.rstrip() for line in raw.splitlines()]


def html_to_text(html: str) -> str:
    return "\n".join(line for line in receipt_lines(html) if line.strip())


def parse_amount(value: str) -> float:
    value = value.strip().replace(" ", "")
    if "," in value and "." in value:
        value = value.replace(".", "").replace(",", ".")
    elif "," in value:
        value = value.replace(",", ".")
    try:
        return float(value)
    except ValueError:
        return 0.0


def extract_total(html: str) -> float | None:
    """Den tatsächlichen Betrag aus dem gedruckten Bon lesen (API liefert oft 0)."""
    for line in receipt_lines(html):
        if re.search(r"\b(zu zahlen|betrag|summe|gesamt|total)\b", line, re.I):
            numbers = re.findall(r"\d+[.,]\d{2}", line)
            if numbers:
                return parse_amount(numbers[-1])
    return None


def parse_items(html: str) -> list[dict]:
    """Artikel aus den data-*-Attributen des HTML-Bons extrahieren."""
    if BeautifulSoup is None or not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    lines = receipt_lines(html)
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for span in soup.find_all(attrs={"data-art-description": True}):
        desc = (span.get("data-art-description") or "").strip()
        unit_raw = (span.get("data-unit-price") or "").strip()
        if not desc:
            continue
        key = (desc, unit_raw)
        if key in seen:
            continue
        seen.add(key)
        qty, amount = 1, parse_amount(unit_raw) if unit_raw else 0.0
        for line in lines:
            if desc in line:
                m = re.search(r"(\d+[.,]\d{2})\s*x\s*(\d+)\s+(\d+[.,]\d{2})", line)
                if m:
                    qty = int(m.group(2))
                    amount = parse_amount(m.group(3))
                break
        items.append({
            "description": desc,
            "unit_price": parse_amount(unit_raw) if unit_raw else 0.0,
            "quantity": qty,
            "amount": amount,
            "tax_type": span.get("data-tax-type") or "",
        })
    return items


def zugferd_xml(ticket: dict, total: float | None) -> bytes:
    """Factur-X/ZUGFeRD-artige XML mit den Bondaten (Basic-Profil, vereinfacht)."""
    ET.register_namespace("rsm", "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100")
    ET.register_namespace("ram", "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100")
    ET.register_namespace("udt", "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100")
    ns = {
        "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
        "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
        "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
    }
    root = ET.Element("{%s}CrossIndustryInvoice" % ns["rsm"])
    ctx = ET.SubElement(root, "{%s}ExchangedDocumentContext" % ns["rsm"])
    ET.SubElement(
        ET.SubElement(ctx, "{%s}GuidelineSpecifiedDocumentContextParameter" % ns["ram"]),
        "{%s}ID" % ns["ram"],
    ).text = "urn:factur-x.eu:1p0:basic"
    doc = ET.SubElement(root, "{%s}ExchangedDocument" % ns["rsm"])
    ET.SubElement(doc, "{%s}ID" % ns["ram"]).text = str(ticket.get("id", ""))
    ET.SubElement(doc, "{%s}TypeCode" % ns["ram"]).text = "380"
    issue = ET.SubElement(doc, "{%s}IssueDateTime" % ns["ram"])
    ET.SubElement(issue, "{%s}DateTimeString" % ns["udt"], {"format": "102"}).text = (
        re.sub(r"\D", "", str(ticket.get("date", "")))[:14] or "20230101000000"
    )

    trans = ET.SubElement(root, "{%s}SupplyChainTradeTransaction" % ns["rsm"])
    agr = ET.SubElement(trans, "{%s}ApplicableHeaderTradeAgreement" % ns["rsm"])
    seller = ET.SubElement(agr, "{%s}SellerTradeParty" % ns["rsm"])
    ET.SubElement(seller, "{%s}Name" % ns["ram"]).text = "Lidl"
    store = ticket.get("store") if isinstance(ticket.get("store"), dict) else {}
    if store.get("name"):
        seller.find("{%s}Name" % ns["ram"]).text = f"Lidl {store['name']}"
    postal = ET.SubElement(seller, "{%s}PostalTradeAddress" % ns["ram"])
    for tag, value in (
        ("PostcodeCode", store.get("postalCode") or ""),
        ("CityName", store.get("locality") or ""),
        ("StreetName", store.get("address") or ""),
        ("CountryID", "DE"),
    ):
        ET.SubElement(postal, "{%s}%s" % (ns["ram"], tag)).text = value

    settlement = ET.SubElement(trans, "{%s}ApplicableHeaderTradeSettlement" % ns["rsm"])
    ET.SubElement(settlement, "{%s}InvoiceCurrencyCode" % ns["ram"]).text = "EUR"
    summation = ET.SubElement(
        settlement, "{%s}ApplicableTradeSettlementHeaderMonetarySummation" % ns["ram"]
    )
    grand = total if total is not None else float(ticket.get("totalAmount") or 0)
    for tag, value in (("GrandTotalAmount", grand), ("DuePayableAmount", grand)):
        el = ET.SubElement(summation, "{%s}%s" % (ns["ram"], tag))
        el.text = f"{value:.2f}"
        el.set("currencyID", "EUR")

    for item in parse_items(ticket.get("htmlPrintedReceipt") or ""):
        line = ET.SubElement(trans, "{%s}IncludedSupplyChainTradeLineItem" % ns["rsm"])
        agreed = ET.SubElement(
            line, "{%s}AssociatedDocumentLineDocument" % ns["ram"]
        )
        ET.SubElement(agreed, "{%s}LineID" % ns["ram"]).text = item["description"][:30]
        trade = ET.SubElement(line, "{%s}SpecifiedTradeProduct" % ns["ram"])
        ET.SubElement(trade, "{%s}Name" % ns["ram"]).text = item["description"]

    ET.indent(root, space="  ")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            + ET.tostring(root, encoding="unicode")).encode("utf-8")


def write_pdf(path: Path, ticket: dict, total: float | None) -> None:
    """Bon als PDF rendern und Factur-X-XML einbetten (ZUGFeRD-artig)."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
    except ImportError:
        raise RuntimeError("Für PDF-Export wird reportlab benötigt.")

    lines = receipt_lines(ticket.get("htmlPrintedReceipt") or "")
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    c.setTitle(f"Lidl Kassenbon {ticket.get('id', '')}")
    c.setAuthor("Lidl")
    font, size, leading = "Courier", 8, 9.5
    y = height - 38
    for line in lines:
        if y < 35:
            c.showPage()
            y = height - 38
        c.setFont(font, size)
        c.drawString(35, y, line[:115])
        y -= leading
    if total is not None:
        c.setFont("Courier-Bold", 9)
        c.drawString(35, y - 4, f"Gesamtbetrag: {total:.2f} EUR")
    c.save()

    try:
        from pypdf import PdfWriter

        writer = PdfWriter(clone_from=str(path))
        writer.add_attachment("factur-x.xml", zugferd_xml(ticket, total))
        with open(path, "wb") as fh:
            writer.write(fh)
    except Exception as exc:
        print(f"   (!) XML-Einbettung nicht möglich: {exc}")


def receipt_exists(receipts: Path, rid: str) -> bool:
    """Egal in welchem Format – Hauptsache, der Bon ist lokal vorhanden."""
    return any(receipts.glob(f"{rid}.*"))


def download(
    s: requests.Session,
    out: Path,
    limit: int,
    only_html: bool,
    skip_existing: bool = False,
    fmt: str | None = None,
) -> None:
    """fmt=None -> JSON+HTML+TXT (klassische CLI), sonst nur das gewählte Format."""
    print("[*] Lade Ticketliste ...")
    tickets = fetch_tickets(s)
    print(f"[+] {len(tickets)} Einkäufe in der Historie gefunden.")

    receipts = out / "receipts"
    receipts.mkdir(parents=True, exist_ok=True)
    formats = [fmt] if fmt else ["json", "html", "txt"]

    saved = skipped = errors = 0
    for i, t in enumerate(tickets, 1):
        rid, has_html, meta = norm_ticket(t)
        if not rid:
            skipped += 1
            continue
        if only_html and not has_html:
            skipped += 1
            continue
        if skip_existing and receipt_exists(receipts, rid):
            skipped += 1
            continue
        if limit and saved >= limit:
            print(f"[.] Limit von {limit} erreicht.")
            break

        print(f"[{i}/{len(tickets)}] Bon {rid} ...", end=" ", flush=True)
        try:
            r = s.get(
                f"{TICKETS_API}/{rid}",
                params={"country": COUNTRY, "languageCode": LANGUAGE},
                timeout=25,
            )
            if r.status_code != 200:
                print(f"HTTP {r.status_code} – übersprungen")
                errors += 1
                continue
            data = r.json()
            ticket = data.get("ticket", data)
            printed = ticket.get("htmlPrintedReceipt") or ""
            total = extract_total(printed)
            if total is None and ticket.get("totalAmount"):
                total = float(ticket["totalAmount"])
            date = str(ticket.get("date", meta.get("date", "?")))[:10]

            written: list[str] = []
            if "json" in formats:
                (receipts / f"{rid}.json").write_text(
                    json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                written.append("JSON")
            if "html" in formats and printed:
                (receipts / f"{rid}.html").write_text(printed, encoding="utf-8")
                written.append("HTML")
            if "txt" in formats and printed:
                (receipts / f"{rid}.txt").write_text(html_to_text(printed), encoding="utf-8")
                written.append("TXT")
            if "pdf" in formats and printed:
                write_pdf(receipts / f"{rid}.pdf", ticket, total)
                written.append("PDF")

            amount = f"{total:.2f} EUR" if total is not None else "Betrag ?"
            extra = " + " + "/".join(written) if written else ""
            print(f"OK ({date}, {amount}{extra})")
            saved += 1
        except Exception as e:
            print(f"Fehler: {e}")
            errors += 1
        time.sleep(0.25)

    (out / "tickets.json").write_text(
        json.dumps(tickets, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[✓] Fertig: {saved} Bons gespeichert, {skipped} übersprungen, {errors} Fehler.")
    print(f"[✓] Ausgabe: {out.resolve()}")


def download_single_urls(
    cdp: CDP, s: requests.Session, out: Path, urls: list[str], fmt: str | None = None
) -> None:
    """Falls direkte purchase-detail-Links (mit ?t=...) vorliegen."""
    single = out / "single"
    single.mkdir(parents=True, exist_ok=True)
    cdp.call("Page.enable")
    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] Öffne {url[:110]} ...")
        cdp.call("Page.navigate", {"url": url})
        cdp.wait_for("document.readyState === 'complete'", timeout=30)
        time.sleep(5)  # SPA rendern lassen
        html = str(cdp.ev("document.documentElement.outerHTML") or "")
        text = str(cdp.ev("document.body.innerText") or "")
        token = urlparse(url).query
        m = re.search(r"(?:^|&)t=([^&]+)", token)
        name = (m.group(1) if m else f"url{i}")[:60]
        if fmt in (None, "html"):
            (single / f"{name}.html").write_text(html, encoding="utf-8")
        if fmt in (None, "txt"):
            (single / f"{name}.txt").write_text(text, encoding="utf-8")
        if fmt == "pdf":
            ticket = {"id": name, "date": "", "htmlPrintedReceipt": html}
            write_pdf(single / f"{name}.pdf", ticket, extract_total(html))
        print(f"[+] gespeichert: {single / (name + ('.pdf' if fmt == 'pdf' else '.txt'))}")
        print("   Vorschau: " + " | ".join(text.splitlines()[:5])[:200])


# --------------------------------------------------------------------------- #
# Geführter Modus: Konfiguration + Menü
# --------------------------------------------------------------------------- #
def default_download_dir() -> Path:
    """XDG-Downloadordner, sonst ~/Downloads."""
    try:
        p = Path(subprocess.check_output(
            ["xdg-user-dir", "DOWNLOAD"], text=True
        ).strip()).expanduser()
        if p and p != Path.home():
            return p
    except Exception:
        pass
    return Path.home() / "Downloads"


def load_config() -> dict:
    try:
        if CONFIG_FILE.exists():
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.chmod(CONFIG_FILE, 0o600)


def read_password(email: str | None, cfg: dict) -> str | None:
    if email:
        try:
            import keyring

            pw = keyring.get_password(KEYRING_SERVICE, email)
            if pw:
                return pw
        except Exception:
            pass
    return cfg.get("password") or None


def store_password(email: str, password: str, cfg: dict) -> None:
    cfg.pop("password", None)
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, email, password)
        if keyring.get_password(KEYRING_SERVICE, email) == password:
            print("[+] Passwort im System-Keyring gespeichert.")
            return
    except Exception:
        pass
    cfg["password"] = password
    print("(!) Keyring nicht nutzbar – Passwort in config.json (chmod 600) gespeichert.")


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    return input(f"{prompt}{suffix}: ").strip() or default


def ask_choice(prompt: str, valid: set[str]) -> str:
    while True:
        value = input(f"{prompt}: ").strip()
        if value in valid:
            return value
        print(f"  Bitte eine Zahl aus {', '.join(sorted(valid))} eingeben.")


def setup_account(cfg: dict) -> None:
    email = ask("Lidl-E-Mail", cfg.get("email", ""))
    if "@" not in email:
        print("(!) Das sieht nicht wie eine E-Mail-Adresse aus.")
        return
    password = getpass.getpass("Lidl-Passwort (Eingabe bleibt unsichtbar): ")
    if not password:
        print("(!) Kein Passwort eingegeben.")
        return
    cfg["email"] = email
    store_password(email, password, cfg)
    save_config(cfg)
    print(f"[+] Account gespeichert: {email}")


def setup_output_dir(cfg: dict) -> None:
    current = cfg.get("output_dir") or str(default_download_dir())
    value = ask("Speicherort für eBons (Enter = Standard: Downloads)", current)
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"(!) Ordner kann nicht erstellt werden: {exc}")
        return
    cfg["output_dir"] = str(path)
    save_config(cfg)
    print(f"[+] Speicherort gespeichert: {path}")


EXPORT_FORMATS = {"1": "pdf", "2": "json", "3": "html", "4": "txt"}
FORMAT_NAMES = {"pdf": "PDF (mit eingebetteten Daten)", "json": "JSON",
                "html": "HTML", "txt": "TXT"}


def effective_output_dir(cfg: dict) -> Path:
    return Path(cfg.get("output_dir") or default_download_dir()).expanduser()


def effective_format(cfg: dict) -> str:
    return cfg.get("export_format") or "pdf"


def count_receipts(out: Path) -> int:
    receipts = out / "receipts"
    if not receipts.is_dir():
        return 0
    return len({p.stem for p in receipts.iterdir() if p.is_file()})


def print_guided_header(cfg: dict) -> None:
    email = cfg.get("email") or "– noch nicht eingerichtet"
    out = effective_output_dir(cfg)
    default_note = "" if cfg.get("output_dir") else " (Standard)"
    fmt = effective_format(cfg)
    pw = "gespeichert" if read_password(cfg.get("email"), cfg) else "fehlt"
    print("\n" + "=" * 56)
    print("  Lidl eBons – geführter Modus")
    print("=" * 56)
    print(f"  Konto:       {email}")
    print(f"  Passwort:    {pw}")
    print(f"  Speicherort: {out}{default_note}")
    print(f"  Export:      {FORMAT_NAMES.get(fmt, fmt)}"
          + ("" if cfg.get("export_format") else " (Standard)"))
    print(f"  Bons lokal:  {count_receipts(out)}")


def setup_export_format(cfg: dict) -> None:
    current = effective_format(cfg)
    print("\n  Export-Format wählen:")
    for key, name in (("1", "pdf"), ("2", "json"), ("3", "html"), ("4", "txt")):
        marker = " ← aktuell" if EXPORT_FORMATS[key] == current else ""
        print(f"    {key}) {FORMAT_NAMES[name]}{marker}")
    choice = ask_choice("Auswahl (Enter = PDF)", set(EXPORT_FORMATS) | {""})
    if not choice:
        choice = "1"
    cfg["export_format"] = EXPORT_FORMATS[choice]
    save_config(cfg)
    print(f"[+] Export-Format gespeichert: {FORMAT_NAMES[cfg['export_format']]}")


def setup_menu(cfg: dict) -> None:
    while True:
        print("\n  --- Erste Einrichtung ---")
        print("  1) Account einrichten (E-Mail & Passwort)")
        print("  2) Speicherort für eBons festlegen")
        print("  3) Export-Format wählen")
        print("  0) Zurück")
        choice = ask_choice("Auswahl", {"0", "1", "2", "3"})
        if choice == "0":
            return
        if choice == "1":
            setup_account(cfg)
        elif choice == "2":
            setup_output_dir(cfg)
        elif choice == "3":
            setup_export_format(cfg)


def guided_ready(cfg: dict) -> bool:
    email = cfg.get("email")
    if not email or not read_password(email, cfg):
        print("\n(!) Bitte zuerst unter 'Erste Einrichtung' einen Account einrichten.")
        return False
    return True


def run_guided_fetch(cfg: dict, all_bons: bool) -> None:
    email = cfg["email"]
    password = read_password(email, cfg)
    out = effective_output_dir(cfg)
    fmt = effective_format(cfg)
    out.mkdir(parents=True, exist_ok=True)
    headful = bool(cfg.get("headful", False))  # nur im Notfall, z. B. CAPTCHA

    # Beim ersten Lauf die Default-Einstellungen übernehmen
    if not cfg.get("output_dir") or not cfg.get("export_format"):
        cfg["output_dir"] = str(out)
        cfg["export_format"] = fmt
        save_config(cfg)

    mode = "ALLE Kassenbons" if all_bons else "nur NEUE Kassenbons"
    print(f"\n[*] Modus: {mode} | Format: {FORMAT_NAMES.get(fmt, fmt)} | Pfad: {out}")
    s = get_session(cfg, lambda: email, lambda: password, headful, out / "debug")
    download(s, out, limit=0, only_html=False,
             skip_existing=not all_bons, fmt=fmt)
    input("\n[Enter] zum Fortfahren ...")


def guided_main() -> None:
    cfg = load_config()
    while True:
        print_guided_header(cfg)
        print("\n  1) Erste Einrichtung")
        print("  2) Alle Kassenbons abrufen")
        print("  3) Neue Kassenbons abrufen")
        print("  0) Beenden")
        choice = ask_choice("\nAuswahl", {"0", "1", "2", "3"})
        if choice == "0":
            print("Bis bald.")
            return
        if choice == "1":
            setup_menu(cfg)
            continue
        if not guided_ready(cfg):
            input("\n[Enter] zum Fortfahren ...")
            continue
        try:
            run_guided_fetch(cfg, all_bons=(choice == "2"))
        except Exception as exc:
            print(f"\n[!] Abruf fehlgeschlagen: {exc}")
            input("[Enter] zum Fortfahren ...")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    p = argparse.ArgumentParser(description="Lidl eBons herunterladen (Testskript)")
    p.add_argument("--email", help="Lidl-E-Mail (sonst env LIDL_EMAIL / Prompt)")
    p.add_argument("--password", help="Lidl-Passwort (sonst env LIDL_PASSWORD / Prompt)")
    p.add_argument("--out", type=Path, default=Path("bons"), help="Ausgabeordner (default: bons)")
    p.add_argument("--profile", type=Path, default=Path(".chrome-profile"),
                   help="Chrome-Profil für persistente Session")
    p.add_argument("--headful", action="store_true",
                   help="Nur im Notfall: Chromefenster anzeigen (CAPTCHA / externer Login)")
    p.add_argument("--limit", type=int, default=0, help="Nur N Bons laden (0 = alle)")
    p.add_argument("--only-html", action="store_true", help="Nur Bons mit HTML-Druck laden")
    p.add_argument("--format", choices=("pdf", "json", "html", "txt"), default=None,
                   help="Exportformat (default: JSON+HTML+TXT wie bisher)")
    p.add_argument("--url", action="append", default=[], metavar="URL",
                   help="Direkte purchase-detail-URL(s) statt API (mehrfach möglich)")
    p.add_argument("--check", action="store_true",
                   help="Nur Login + API-Test, keine Bons herunterladen")
    p.add_argument("--chrome", help="Pfad zur Chrome-Binary")
    args = p.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    cfg = {"profile_dir": str(args.profile)}
    cached: dict[str, str] = {}

    def get_email() -> str:
        if "email" not in cached:
            cached["email"] = (
                args.email or os.environ.get("LIDL_EMAIL") or input("[?] Lidl-E-Mail: ")
            ).strip()
        return cached["email"]

    def get_password() -> str:
        if "password" not in cached:
            cached["password"] = (
                args.password or os.environ.get("LIDL_PASSWORD") or getpass("[?] Lidl-Passwort: ")
            )
        return cached["password"]

    s = get_session(cfg, get_email, get_password, args.headful,
                    args.out / "debug", chrome_path=args.chrome)

    if args.check:
        r = s.get(TICKETS_API, params={"country": COUNTRY, "page": 1}, timeout=25)
        r.raise_for_status()
        data = r.json()
        items = data if isinstance(data, list) else (
            data.get("items") if isinstance(data, dict) else None
        )
        count = len(items) if isinstance(items, list) else 0
        total = data.get("totalCount") if isinstance(data, dict) else None
        print(f"[✓] API-Test OK: {count} Bons auf Seite 1"
              + (f", gesamt {total}" if total else ""))
        return

    if args.url:
        port = free_port()
        proc = start_chrome(args.chrome or find_chrome(), args.profile,
                            args.headful, port)
        try:
            cdp = connect_chrome(port)
            try:
                set_browser_cookies(cdp, s)
                download_single_urls(cdp, s, args.out, args.url, fmt=args.format)
            finally:
                cdp.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
    else:
        download(s, args.out, args.limit, args.only_html, fmt=args.format)


if __name__ == "__main__":
    try:
        # Ohne Argumente -> geführter Modus; mit Argumenten -> klassische CLI
        guided_main() if len(sys.argv) == 1 else main()
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        sys.exit(130)
    except Exception as exc:
        print(f"\n[!] Fehler: {exc}", file=sys.stderr)
        sys.exit(1)
