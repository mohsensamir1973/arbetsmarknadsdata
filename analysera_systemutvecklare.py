"""
Analysrutin för rådata om Systemutvecklare-annonser (spara_raadata.py-filerna).

Körs lokalt mot mappen med de dagliga JSON-filerna. Producerar kompakta
CSV-sammanställningar (inte rådata) som är enkla att dela och analysera vidare.

Avsiktligt INTE inkluderat här: klassificering av arbetsgivartyp
(Bemanning/Rekrytering, Konsultbolag, Direktarbetsgivare). Den logiken finns
redan i arbetsmarknadsindex.py - bättre att slå ihop mot den listan i ett
separat steg än att duplicera samma klassificering på två ställen (vi har
sett två buggar idag orsakade av precis den sortens duplicering).

Användning:
    python analysera_systemutvecklare.py /sökväg/till/mapp/med/json-filer
"""

import json
import sys
import glob
import os
from collections import defaultdict
import csv

# Skriptets egen mapp - output skrivs alltid hit, oavsett varifrån
# kommandot körs. Löser buggen där systemutvecklare_sokord.csv hamnade i
# C:\Users\Fahmi istället för Arbetsmarknadsindex-mappen (2026-09-18) -
# open("filnamn.csv", "w") utan sökväg skriver till terminalens aktuella
# mapp, inte till skriptets egen.
SKRIPT_MAPP = os.path.dirname(os.path.abspath(__file__))


def hitta_filer(mapp):
    """Söker igenom mappen och ALLA undermappar efter systemutvecklare-filer,
    oavsett filnamn eller mappstruktur (raw/månad/dag/json, platt, eller annat).
    Identifierar rätt filer genom att öppna och kolla metadata.roll, inte genom
    filnamnet - robust oavsett hur mapparna råkar vara organiserade."""
    trafflista = []
    for root, _, filnamn in os.walk(mapp):
        for namn in filnamn:
            if not namn.lower().endswith(".json"):
                continue
            fp = os.path.join(root, namn)
            try:
                with open(fp, encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("metadata", {}).get("roll") == "systemutvecklare":
                    trafflista.append(fp)
            except (json.JSONDecodeError, UnicodeDecodeError, KeyError):
                continue  # inte en av våra filer, hoppa över tyst
    return sorted(trafflista)


def load_dag(filepath):
    """Läser en dags-fil, returnerar (datum, lista av förenklade annonsposter)."""
    with open(filepath, encoding="utf-8") as f:
        data = json.load(f)
    datum = data["metadata"]["datum"]
    poster = []
    for h in data["hits"]:
        emp = h.get("employer") or {}
        addr = h.get("workplace_address") or {}
        poster.append({
            "datum": datum,
            "id": h.get("id"),
            "external_id": h.get("external_id"),
            "arbetsgivare": emp.get("name"),
            "org_nummer": emp.get("organization_number"),
            "kommun": addr.get("municipality"),
            "lan": addr.get("region"),
            "rubrik": h.get("headline"),
            "publicerad": h.get("publication_date"),
            "senast_publicerad": h.get("last_publication_date"),
            "borttagen": h.get("removed"),
        })
    return datum, poster


def kor_analys(mapp):
    filer = hitta_filer(mapp)
    if not filer:
        print(f"Inga systemutvecklare-filer hittades i {mapp} eller dess undermappar.")
        print("Kontrollera att sökvägen faktiskt pekar på din raw-data-mapp.")
        return

    print(f"Hittade {len(filer)} dagsfiler (sökte igenom alla undermappar under {mapp})")

    alla_dagar = {}  # datum -> lista av poster
    for fp in filer:
        datum, poster = load_dag(fp)
        alla_dagar[datum] = poster
        print(f"  {datum}: {len(poster)} annonser")

    # ── 1. Arbetsgivare: både unika annonser OCH "annons-dagar" (samma
    # annons som ligger ute länge räknas en gång per dag den syns) ──
    # Två olika mått, med rimlig anledning till varför båda finns:
    #   Antal_unika_annonser = hur många olika tjänster de faktiskt postat
    #   Summa_annons_dagar   = hur mycket "skärmyta" de haft totalt sett
    # De ger olika svar (ett bolag med få men långlivade annonser kan ha
    # högre "annons-dagar" än ett bolag med fler, snabbare omsatta annonser)
    # - bra att kunna se båda och veta vilket som är vilket.
    arbetsgivare_per_dag = defaultdict(lambda: defaultdict(int))
    arbetsgivare_unika_id = defaultdict(set)
    for datum, poster in alla_dagar.items():
        for p in poster:
            arbetsgivare_per_dag[p["arbetsgivare"]][datum] += 1
            arbetsgivare_unika_id[p["arbetsgivare"]].add(p["id"])

    with open(os.path.join(SKRIPT_MAPP, "systemutvecklare_arbetsgivare.csv"), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        datumkolumner = sorted(alla_dagar.keys())
        writer.writerow(["Arbetsgivare", "Antal_unika_annonser", "Summa_annons_dagar"] + datumkolumner)
        rader = []
        for namn, per_dag in arbetsgivare_per_dag.items():
            unika = len(arbetsgivare_unika_id[namn])
            summa_dagar = sum(per_dag.values())
            rad = [namn, unika, summa_dagar] + [per_dag.get(d, 0) for d in datumkolumner]
            rader.append((unika, rad))
        rader.sort(reverse=True)
        for _, rad in rader:
            writer.writerow(rad)
    print(f"\nSkrev systemutvecklare_arbetsgivare.csv ({len(arbetsgivare_per_dag)} unika arbetsgivare)")

    # ── 2. Region, antal annonser per dag ──
    region_per_dag = defaultdict(lambda: defaultdict(int))
    for datum, poster in alla_dagar.items():
        for p in poster:
            region_per_dag[p["lan"] or "Okänt"][datum] += 1

    with open(os.path.join(SKRIPT_MAPP, "systemutvecklare_regioner.csv"), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        datumkolumner = sorted(alla_dagar.keys())
        writer.writerow(["Län"] + datumkolumner)
        for lan, per_dag in sorted(region_per_dag.items()):
            writer.writerow([lan] + [per_dag.get(d, 0) for d in datumkolumner])
    print(f"Skrev systemutvecklare_regioner.csv ({len(region_per_dag)} län)")

    # ── 3. Annonslivslängd - kräver konsekutiva dagar för att vara meningsfullt ──
    # Spårar samma annons-id över flera dagsfiler: när dyker den upp första
    # gången, när syns den sist. Bara meningsfullt om filerna är dag-för-dag
    # utan luckor - annars blir "livslängd" missvisande (kan bero på luckan,
    # inte på att annonsen faktiskt legat ute hela tiden).
    forsta_sedd = {}
    sista_sedd = {}
    for datum in sorted(alla_dagar.keys()):
        for p in alla_dagar[datum]:
            aid = p["id"]
            if aid not in forsta_sedd:
                forsta_sedd[aid] = datum
            sista_sedd[aid] = datum

    with open(os.path.join(SKRIPT_MAPP, "systemutvecklare_annonslivslangd.csv"), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Annons_id", "Arbetsgivare", "Rubrik", "Forsta_sedd", "Sista_sedd"])
        alla_poster_per_id = {}
        for datum, poster in alla_dagar.items():
            for p in poster:
                alla_poster_per_id[p["id"]] = p
        for aid, forsta in forsta_sedd.items():
            p = alla_poster_per_id[aid]
            writer.writerow([aid, p["arbetsgivare"], p["rubrik"], forsta, sista_sedd[aid]])
    print(f"Skrev systemutvecklare_annonslivslangd.csv ({len(forsta_sedd)} unika annons-id:n)")

    print("\nKLART. Tre CSV-filer skrivna i aktuell mapp - dela dessa (inte rådatan) för vidare analys.")


# ── Kompetensord/AI-baslinje ────────────────────────────────────────
# Räknar hur ofta olika ord förekommer i annonstexten, dag för dag - ger
# en baslinje att jämföra mot om ett halvår, inte ett bevis på en trend nu.
# 71 dagar mitt i sommaren räcker inte för att avgöra om AI/affärsmindset
# faktiskt förändrar kompetenskraven - bara för att sätta en startpunkt.
SOKORD = {
    "ai_generellt": r"\bai\b",
    "generativ_ai": r"generativ ai",
    "chatgpt": r"chatgpt",
    "copilot": r"copilot",
    "llm": r"\bllm\b",
    "maskininlarning": r"maskininlärning",
    "affarsforstaelse": r"affärsförståelse",
    "affarsmassig": r"affärsmässig",
    "verksamhetsutveckling": r"verksamhetsutveckling",
    "affarsvarde": r"affärsvärde",
    "kommunikativ": r"kommunikativ",
    "senior": r"\bsenior\b",
    "junior": r"\bjunior\b",
}


def kor_sokordsanalys(mapp):
    import re as re_module

    filer = hitta_filer(mapp)
    if not filer:
        print(f"Inga systemutvecklare-filer hittades i {mapp}")
        return

    print(f"Hittade {len(filer)} dagsfiler - räknar sökord i annonstexten (kan ta en stund)")

    monster = {namn: re_module.compile(regex, re_module.IGNORECASE) for namn, regex in SOKORD.items()}

    with open(os.path.join(SKRIPT_MAPP, "systemutvecklare_sokord.csv"), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Datum", "Antal_annonser"] + list(SOKORD.keys()))

        for fp in filer:
            with open(fp, encoding="utf-8") as jf:
                data = json.load(jf)
            datum = data["metadata"]["datum"]
            hits = data["hits"]
            texter = [str((h.get("description") or {}).get("text", "")) for h in hits]

            rad = [datum, len(texter)]
            for namn in SOKORD:
                antal = sum(1 for t in texter if monster[namn].search(t))
                rad.append(antal)
            writer.writerow(rad)
            print(f"  {datum}: klar")

    print("\nSkrev systemutvecklare_sokord.csv - andel av dagens annonser som nämner varje ord, per dag.")


if __name__ == "__main__":
    mapp = sys.argv[1] if len(sys.argv) > 1 else "."
    if len(sys.argv) > 2 and sys.argv[2] == "--sokord":
        kor_sokordsanalys(mapp)
    else:
        kor_analys(mapp)
