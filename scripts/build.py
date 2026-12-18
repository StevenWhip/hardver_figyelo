"""A weboldal adatainak összeállítása.

Bemenet:
  data/candidates.json  a scrape.py eredménye
  data/verdicts.json    az AI döntései a gyűjtőhirdetésekről (ha van)
  docs/result.json      az előző eredmény (ha van), az összevetéshez
Kimenet:
  docs/result.json      a weboldal ebből rajzolja a táblázatokat

A "biztos" jelöltek egyenesen bekerülnek. Az "ellenőrizni" jelöltekből az
AI döntése alapján lesz sor; amelyikről még nincs döntés, az "feldolgozásra
vár" listára kerül. Az új hirdetést és az árváltozást az előző eredménnyel
összevetve jelöljük.

verdicts.json formája (kulcs: a candidates.json "key" mezője, vagyis
"<hirdetés id>@<a releváns leírássorok lenyomata>"):
{
  "7505186@3f2a9c01be": {
    "decidedAt": "2026-12-18T08:05:00Z",
    "entries": [
      {"model": "Ryzen 3 3200G", "price": 14990, "note": "rövid megjegyzés"}
    ]
  }
}
Az üres "entries" azt jelenti, hogy a hirdetésben nincs megfelelő termék.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

CANDIDATES = Path("data/candidates.json")
VERDICTS = Path("data/verdicts.json")
RESULT = Path("docs/result.json")


def load(p: Path, default):
    return json.loads(p.read_text("utf-8")) if p.exists() else default


def main() -> None:
    cand = load(CANDIDATES, None)
    if not cand:
        raise SystemExit("Nincs data/candidates.json")
    verdicts = load(VERDICTS, {})
    prev = load(RESULT, {})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    checked = cand["fetchedAt"]
    out = {"builtAt": now, "lists": {}}

    for name, lst in cand["lists"].items():
        old = prev.get("lists", {}).get(name, {})
        old_items = {i["key"]: i for i in old.get("items", [])}
        rows, pending = [], []
        for c in lst["items"]:
            base = {
                "url": c["url"],
                "location": c["location"],
                "seller": c["seller"],
                "rating": c["rating"],
            }
            if c["status"] == "biztos":
                rows.append({**base, "key": c["id"], "title": c["title"], "price": c["price"]})
                continue
            v = verdicts.get(c.get("key") or f"{c['id']}@{c['posted']}")
            if v is None:
                pending.append({"title": c["title"], "url": c["url"]})
                continue
            for e in v.get("entries", []):
                note = f"Gyűjtőhirdetésből: {c['title']}"
                if e.get("note"):
                    note += f" ({e['note']})"
                rows.append(
                    {
                        **base,
                        "key": f"{c['id']}:{e['model'].lower()}",
                        "title": e["model"],
                        "price": e.get("price"),
                        "note": note,
                    }
                )
        # Összevetés az előző állapottal: mióta látjuk, és változott-e az ára.
        for r in rows:
            o = old_items.get(r["key"])
            r["firstSeen"] = o["firstSeen"] if o else checked
            if o and o.get("price") != r["price"] and None not in (o.get("price"), r["price"]):
                r["prevPrice"], r["priceChangedAt"] = o["price"], checked
            elif o and "prevPrice" in o:
                r["prevPrice"], r["priceChangedAt"] = o["prevPrice"], o["priceChangedAt"]
        out["lists"][name] = {
            "startedAt": old.get("startedAt", checked),
            "checkedAt": checked,
            "scanned": lst["scanned"],
            "items": rows,
            "pending": pending,
        }
    RESULT.parent.mkdir(exist_ok=True)
    RESULT.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    for n, l in out["lists"].items():
        print(f"{n}: {len(l['items'])} sor, {len(l['pending'])} feldolgozásra vár")


if __name__ == "__main__":
    main()
