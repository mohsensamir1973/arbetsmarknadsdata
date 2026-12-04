"""
bemanning_kontroll.py - kontrollmätning för bemanningsindex.

Varför: bemanningsindex.py söker på bolagsnamnet som fritext och filtrerar
sedan på org-nummer. Arbetsförmedlingens API ger bara ut cirka 2 000 träffar
per sökning, så för namn med vanliga ord ("Wikan Personal", "TNG Group")
kan bolagets egna annonser hamna utanför. Den här kontrollen hämtar samma
siffror direkt med filtret employer=<org-nr>, som inte har det taket.

Skriptet ändrar INGET i de publicerade filerna. Det läser dagens rader i
bemanningsindex_trend.csv (namnsökningen) och skriver sida vid sida med
org-nummer-sökningen till bemanningsindex_kontroll.csv.
Körs efter bemanningsindex.py. Stoppar aldrig kedjan.
"""

import csv
import os
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import bemanningsindex as bi

SKRIPT_MAPP = os.path.dirname(os.path.abspath(__file__))
TRENDFIL = os.path.join(SKRIPT_MAPP, "bemanningsindex_trend.csv")
KONTROLLFIL = os.path.join(SKRIPT_MAPP, "bemanningsindex_kontroll.csv")

PAGE_SIZE = 100
PERIODER = [("alla", None), ("30d", 30), ("14d", 14), ("7d", 7)]


def hamta_org(org_nummers, dagar):
    """Antal annonser och tjänster för en lista org-nummer, via employer-filtret."""
    org_set = set(org_nummers)
    annonser = tjanster = 0
    offset = 0
    while True:
        params = [("employer", o) for o in org_nummers]
        params += [("limit", PAGE_SIZE), ("offset", offset)]
        if dagar:
            efter = (datetime.now(timezone.utc) - timedelta(days=dagar)).strftime(
                "%Y-%m-%dT%H:%M:%S")
            params.append(("published-after", efter))
        data = bi.api_request(
            "https://jobsearch.api.jobtechdev.se/search?" + urllib.parse.urlencode(params))
        total = data.get("total", {}).get("value", 0)
        hits = data.get("hits", [])
        for h in hits:
            emp = h.get("employer") or {}
            if emp.get("organization_number", "") not in org_set:
                continue  # säkerhetsfilter, ska inte hända
            annonser += 1
            tjanster += h.get("number_of_vacancies", 1) or 1
        offset += PAGE_SIZE
        if not hits or offset >= total:
            return annonser, tjanster, total
        if offset >= 2000:
            raise RuntimeError(f"fler än 2000 träffar ({total}) även med org-nummer")
        time.sleep(bi.FORDROJNING)


def dagens_namnsokning(datum):
    """Dagens rader från bemanningsindex_trend.csv, per bolag."""
    rader = {}
    with open(TRENDFIL, encoding="utf-8-sig") as f:
        r = csv.reader(f, delimiter=";")
        next(r)
        for rad in r:
            if rad and rad[0] == datum and len(rad) >= 10:
                rader[rad[1]] = rad  # sista raden för dagen vinner, som i dedup.py
    return rader


def main():
    datum = datetime.now().strftime("%Y-%m-%d")
    namn = dagens_namnsokning(datum)
    if not namn:
        print(f"Inga rader för {datum} i {TRENDFIL}, avbryter kontrollen.")
        return

    # Kolumnindex i trendfilen: annonser/tjänster för alla, 30d, 14d, 7d
    kol = {"alla": (2, 3), "30d": (4, 5), "14d": (6, 7), "7d": (8, 9)}

    rader_ut = []
    for bolag, info in bi.BOLAG.items():
        n = namn.get(bolag)
        rad = [datum, bolag]
        try:
            for period, dagar in PERIODER:
                a, t, _ = hamta_org(info["org_nr"], dagar)
                na = n[kol[period][0]] if n else ""
                nt = n[kol[period][1]] if n else ""
                diff = (a - int(na)) if n and na.isdigit() else ""
                rad += [na, a, diff, nt, t]
        except Exception as e:
            print(f"  FEL {bolag}: {e}")
            rad += ["Fel"] * (5 * len(PERIODER))
        rader_ut.append(rad)
        print(f"  {bolag:<25} namn {rad[2]:>5}  org-nr {rad[3]:>5}  diff {rad[4]}")

    ny = not os.path.exists(KONTROLLFIL)
    with open(KONTROLLFIL, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if ny:
            rubrik = ["Datum", "Bolag"]
            for period, _ in PERIODER:
                p = "" if period == "alla" else f" {period}"
                rubrik += [f"Annonser{p} namn", f"Annonser{p} org-nr", f"Diff annonser{p}",
                           f"Tjanster{p} namn", f"Tjanster{p} org-nr"]
            w.writerow(rubrik)
        w.writerows(rader_ut)
    print(f"Sparat: {KONTROLLFIL} ({len(rader_ut)} bolag)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Kontrollen misslyckades: {e}")
        sys.exit(1)
