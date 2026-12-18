"""Nyers HardverApró oldalak letöltése teszteléshez.

Letölti a két listát (minden lapját), valamint néhány gyűjtőhirdetés
oldalát, és változatlanul elmenti őket a raw/ mappába, hogy a szerkezetük
alapján lehessen megírni a feldolgozást.
"""
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests

LISTS = {
    "alaplap": "https://hardverapro.hu/aprok/hardver/alaplap/amd/socket_am4/index.html",
    "proci": "https://hardverapro.hu/aprok/hardver/processzor/amd/socket_am4/index.html",
}
# Példák gyűjtőhirdetésekre, hogy a leírás szerkezete is látszódjon.
SAMPLE_ADS = [
    "https://hardverapro.hu/apro/am4-es_alaplapok_2/friss.html",
    "https://hardverapro.hu/apro/amd_am4-es_processzorok/friss.html",
]
PAGE_SIZE = 100
MAX_PAGES = 10
PAUSE = 3  # másodperc két letöltés között

OUT = Path("raw")
session = requests.Session()
session.headers["User-Agent"] = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
session.headers["Accept-Language"] = "hu-HU,hu;q=0.9"


def get(url: str) -> str:
    r = session.get(url, timeout=30)
    print(f"{r.status_code} {len(r.content):>8} B  {url}")
    r.raise_for_status()
    r.encoding = r.apparent_encoding or "utf-8"
    time.sleep(PAUSE)
    return r.text


def main() -> int:
    OUT.mkdir(exist_ok=True)
    failed = False
    for name, base in LISTS.items():
        for page in range(MAX_PAGES):
            url = base if page == 0 else f"{base}?offset={page * PAGE_SIZE}"
            try:
                html = get(url)
            except requests.RequestException as e:
                print(f"HIBA: {url}: {e}", file=sys.stderr)
                failed = True
                break
            (OUT / f"{name}_{page}.html").write_text(html, encoding="utf-8")
            # Van-e következő lap? A lapozó linkjében szerepel a következő offset.
            if f"offset={(page + 1) * PAGE_SIZE}" not in html:
                break
    for i, url in enumerate(SAMPLE_ADS):
        try:
            (OUT / f"hirdetes_{i}.html").write_text(get(url), encoding="utf-8")
        except requests.RequestException as e:
            print(f"HIBA: {url}: {e}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
