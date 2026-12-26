"""HardverApró listák feldolgozása tiszta JSON-ná.

Letölti a figyelt kategóriák összes listaoldalát, kiszűri az egyértelmű
találatokat, a gyűjtőhirdetéseknek pedig letölti a leírását, és abból csak
a releváns sorokat tartja meg. Az eredmény a data/candidates.json, amit
az AI már weboldal nélkül fel tud dolgozni.

Használat:
    python scripts/scrape.py                 # éles letöltés
    python scripts/scrape.py --offline raw   # tesztelés letöltött oldalakon
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

BASE = "https://hardverapro.hu"
TZ = ZoneInfo("Europe/Budapest")
PAGE_SIZE = 100
MAX_PAGES = 10
PAUSE = 3  # másodperc két letöltés között, hogy kíméljük az oldalat
DATA = Path("data")
OUT = DATA / "candidates.json"
CACHE = DATA / "descriptions.json"

# --- Mintázatok -------------------------------------------------------------

# Integrált grafikás AM4 processzorok (G, GE, GT; PRO változatok is).
APU = re.compile(
    r"(?<![0-9])(?:"
    r"(?:2200|2400|3200|3400|4300|4350|4600|4650|4700|4750|5300|5500|5600|5700|5750)\s?-?(?:GE|GT|G)"
    r"|(?:200|220|240|300|320)\s?GE|3000\s?G|3050\s?GE|3150\s?GE?"
    r")(?![a-z0-9])",
    re.I,
)
# ITX alaplap: "ITX" szó, vagy lapkakészlet utáni "I" (A320I, B450-I, B450 I, X570-I).
ITX = re.compile(
    r"itx|(?<![0-9])[abx]\d{3}\s?-?\s?i(?![a-z0-9áéíóöőúüű])",
    re.I,
)
# Bármilyen konkrét típusszám a címben (Ryzen 5600, A10-9700, B450 stb.).
CPU_MODEL = re.compile(r"(?<![0-9])\d{4}[a-z0-9]*|\ba\d{1,2}-\d{4}", re.I)
BOARD_MODEL = re.compile(r"(?<![0-9])[abx]\d{3}", re.I)
# Gyűjtőhirdetésre utaló szavak.
BUNDLE = re.compile(
    r"processzorok|procik|cpu-?k\b|alaplapok|deszkák|egyben|félkonfig|fél konfig|gyűjt",
    re.I,
)
WANTED = re.compile(r"^\s*keres|keresek|keresem|vennék|veszek|felvásárl|cserél", re.I)
SOLD = re.compile(r"elkelt|eladva|eladott", re.I)

LISTS = {
    "alaplap": {
        "url": f"{BASE}/aprok/hardver/alaplap/amd/socket_am4/index.html",
        "target": ITX,
        "model": BOARD_MODEL,
        "max_price": None,
    },
    "proci": {
        "url": f"{BASE}/aprok/hardver/processzor/amd/socket_am4/index.html",
        "target": APU,
        "model": CPU_MODEL,
        "max_price": 20000,
    },
}

# --- Segédfüggvények --------------------------------------------------------

session = requests.Session()
session.headers.update(
    {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
        "Accept-Language": "hu-HU,hu;q=0.9",
    }
)


def fetch(url: str) -> str:
    r = session.get(url, timeout=30)
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    print(f"  {r.status_code} {len(r.content):>7} B  {url}")
    time.sleep(PAUSE)
    return r.text


def text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def parse_price(s: str) -> int | None:
    digits = re.sub(r"[^\d]", "", s)
    return int(digits) if digits and "ft" in s.lower() else None


def parse_time(s: str, now: datetime) -> str | None:
    """'ma 09:38', 'tegnap 17:02' vagy '2026-12-13' -> ISO dátum/idő (helyi idő)."""
    s = s.strip().lower()
    m = re.match(r"(ma|tegnap)\s+(\d{1,2}):(\d{2})", s)
    if m:
        day = now.date() - timedelta(days=1 if m[1] == "tegnap" else 0)
        return f"{day.isoformat()}T{int(m[2]):02d}:{m[3]}"
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m[1] if m else None


def parse_list_page(html: str, now: datetime) -> tuple[list[dict], int | None]:
    soup = BeautifulSoup(html, "html.parser")
    ads = []
    for li in soup.select("li.media[data-uadid]"):
        a = li.select_one(".uad-col-title h1 a")
        if not a:
            continue
        url = a["href"]
        price_el = li.select_one(".uad-col-price .uad-price")
        price_text = text(price_el.select_one(".text-nowrap")) if price_el else ""
        user = li.select_one(".uad-user-text")
        time_el = li.select_one(".uad-col-info .uad-time time")
        ads.append(
            {
                "id": li["data-uadid"],
                "url": url if url.startswith("http") else BASE + url,
                "title": text(a),
                "price": parse_price(price_text),
                "priceText": price_text,
                "iced": "uad-status-iced" in li.get("class", []),
                "seller": text(user.select_one("a")) if user else "",
                "rating": text(user.select_one(".uad-rating")) if user else "",
                "location": text(li.select_one(".uad-cities")),
                "posted": parse_time(text(time_el), now) if time_el else None,
                "business": "uad-business-user" in li.get("class", []),
            }
        )
    # A lapozó legördülője a tartományokat sorolja fel ("201 - 202"):
    # ebből derül ki, hány hirdetésnek kellene lennie összesen. Csak a lapozó
    # elemeit nézzük, mert a címekben is van hasonló minta (pl. "A10-9700").
    ranges = []
    for el in soup.select(".nav-pager .dropdown-item"):
        m = re.fullmatch(r"\d+\s*-\s*(\d+)", text(el))
        if m:
            ranges.append(int(m[1]))
    return ads, max(ranges) if ranges else None


def parse_description(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    box = soup.select_one(".uad-content") or soup.select_one(".rtif-content")
    if not box:
        return ""
    for br in box.find_all("br"):
        br.replace_with("\n")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in box.get_text("\n").split("\n")]
    return "\n".join(ln for ln in lines if ln)


def relevant_lines(desc: str, pattern: re.Pattern) -> list[str]:
    """A leírás azon sorai, amelyek a keresett típust említik (ha az ár a
    következő sorban áll, azt is hozzávesszük)."""
    lines = desc.split("\n")
    out = []
    for i, ln in enumerate(lines):
        if pattern.search(ln):
            out.append(ln)
            if not re.search(r"\d[\d .]*\s*(ft|e\s?ft|k\b|ezer)", ln, re.I) and i + 1 < len(lines):
                out.append(lines[i + 1])
    return out[:20]


# --- Fő logika --------------------------------------------------------------


def classify(ad: dict, cfg: dict) -> tuple[str, str] | None:
    """Visszaad (állapot, ok) párt, vagy None-t, ha a hirdetés nem érdekes.
    Állapot: 'biztos' (egyértelmű találat) vagy 'ellenőrizni' (a leírás dönt)."""
    title = ad["title"]
    if ad["iced"]:
        return None
    if ad["priceText"].lower() in ("keresem", "csere") or WANTED.search(title):
        return None
    if SOLD.search(title):
        return None
    hits = cfg["target"].findall(title)
    models = cfg["model"].findall(title)
    is_bundle = bool(BUNDLE.search(title))
    max_price = cfg["max_price"]
    if hits:
        multi = len(set(m.lower() for m in models)) > 1 or "+" in title or is_bundle
        if multi:
            return "ellenőrizni", "Több termék a címben, az ár a leírásból derül ki"
        if max_price is None or (ad["price"] is not None and ad["price"] <= max_price):
            return "biztos", "Típus a címben"
        return None
    if is_bundle or not models:
        return "ellenőrizni", "Gyűjtőhirdetés vagy típus nélküli cím"
    return None


def scrape(offline: Path | None) -> dict:
    now = datetime.now(TZ)
    cache = json.loads(CACHE.read_text("utf-8")) if CACHE.exists() else {}
    offline_ads = {}
    if offline:
        for f in offline.glob("hirdetes_*.html"):
            html = f.read_text("utf-8")
            m = re.search(r"/apro/([^/\"']+)/", html)
            title = BeautifulSoup(html, "html.parser").title
            if title:
                offline_ads[title.get_text().rsplit(" - ", 1)[0].strip()] = html

    result = {"fetchedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "lists": {}}
    new_cache = {}
    for name, cfg in LISTS.items():
        print(f"{name}:")
        ads, expected = [], None
        for page in range(MAX_PAGES):
            if offline:
                f = offline / f"{name}_{page}.html"
                if not f.exists():
                    break
                html = f.read_text("utf-8")
            else:
                url = cfg["url"] if page == 0 else f"{cfg['url']}?offset={page * PAGE_SIZE}"
                html = fetch(url)
            page_ads, total = parse_list_page(html, now)
            expected = total or expected
            ads += page_ads
            if not page_ads or f"offset={(page + 1) * PAGE_SIZE}" not in html:
                break
        # Biztonsági ellenőrzés: ha az oldal szerkezete megváltozott, ne
        # írjunk felül semmit egy üres vagy csonka listával.
        if not ads:
            raise RuntimeError(f"{name}: egyetlen hirdetést sem sikerült kiolvasni")
        if expected and len({a['id'] for a in ads}) < expected * 0.9:
            raise RuntimeError(f"{name}: csak {len(ads)} hirdetés a várt {expected} helyett")

        seen, items, dropped = set(), [], []
        for ad in ads:
            if ad["id"] in seen:  # lapozás közben előrecsúszott hirdetés
                continue
            seen.add(ad["id"])
            verdict = classify(ad, cfg)
            if not verdict:
                continue
            status, reason = verdict
            item = {**ad, "key": f"{ad['id']}@{ad['posted']}", "status": status, "reason": reason}
            for k in ("iced", "business"):
                item.pop(k)
            if status == "ellenőrizni":
                key = f"{ad['id']}@{ad['posted']}"  # a leírás-gyorsítótár kulcsa
                desc = cache.get(key)
                if desc is None:
                    if offline:
                        html = offline_ads.get(ad["title"])
                        desc = parse_description(html) if html else None
                    else:
                        desc = parse_description(fetch(ad["url"]))
                if desc is None:
                    item["descriptionLines"] = None
                    item["reason"] += " (leírás nincs letöltve)"
                    items.append(item)
                    continue
                new_cache[key] = desc
                lines = relevant_lines(desc, cfg["target"])
                if not lines:
                    dropped.append(ad["title"])
                    continue
                item["descriptionLines"] = lines
                # Az AI döntésének kulcsa a releváns sorok tartalmából készül, így
                # csak akkor kell újra döntenie, ha ezek a sorok megváltoztak
                # (a hirdetés puszta frissítése, "felhúzása" nem számít).
                digest = hashlib.sha1("\n".join(lines).encode()).hexdigest()[:10]
                item["key"] = f"{ad['id']}@{digest}"
            items.append(item)
        result["lists"][name] = {
            "url": cfg["url"],
            "scanned": len(seen),
            "expected": expected,
            "items": items,
            "droppedBundles": dropped,
        }
        print(f"  {len(seen)} hirdetés, {len(items)} jelölt, {len(dropped)} gyűjtő találat nélkül")
    if not offline:
        CACHE.write_text(json.dumps(new_cache, ensure_ascii=False, indent=1), "utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", type=Path, help="letöltött nyers oldalak mappája")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    try:
        result = scrape(args.offline)
    except Exception as e:  # noqa: BLE001
        print(f"HIBA, az előző eredmény marad: {e}", file=sys.stderr)
        return 1
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    print(f"Mentve: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
