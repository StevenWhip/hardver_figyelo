# Hardver hirdetésfigyelő

HardverApró hirdetések figyelése: AM4 ITX alaplapok és integrált grafikás AM4 processzorok.

- `scripts/fetch_raw.py`: letölti a nyers listaoldalakat és néhány gyűjtőhirdetést a `raw/` mappába (teszt).
- `.github/workflows/fetch-raw.yml`: GitHub Actions folyamat, ami lefuttatja a szkriptet és elmenti az eredményt.
- `scripts/scrape.py`: a valódi feldolgozó. Végiglapozza a listákat, kiszűri az egyértelmű találatokat (ITX alaplap, G-s AM4 processzor 20 000 Ft-ig), a gyűjtőhirdetéseknek csak a releváns leírássorait tartja meg, és a `data/candidates.json` fájlba menti. Ha a lista üres vagy csonka, nem ír felül semmit.
- `.github/workflows/scrape.yml`: lefuttatja a feldolgozót és elmenti az eredményt.

Helyi teszt a letöltött oldalakon: `python scripts/scrape.py --offline raw --out /tmp/candidates.json`
