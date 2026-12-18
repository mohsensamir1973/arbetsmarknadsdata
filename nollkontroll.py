"""
Nollkontroll: stoppar körningen (exit 1) om en post som dagen innan hade
över 20 annonser visar 0 i dag. En 0 av det slaget är nästan alltid ett tomt
svar från AF:s API och inte ett riktigt värde. Hellre en lucka än ett fel 0.

Körs efter dedup.py och före push. Läser CSV-filerna i aktuell mapp.
Användning: python nollkontroll.py [ÅÅÅÅ-MM-DD]   (standard: dagens datum)

Jämför mot närmast föregående datum som finns i filen. En post som finns
föregående dag men saknas helt i dag räknas som 0.
"""
import csv
import sys
from datetime import date

TROSKEL = 20  # föregående dags värde måste vara över detta för att 0 ska stoppa

# (fil, kolumn för namn, kolumn för antal annonser, vad posten är)
KONTROLLER = [
    ("bemanningsindex_trend.csv", 1, 2, "bolag"),
    ("arbetsmarknadsindex_trend.csv", 1, 4, "roll"),
    ("arbetsmarknadsindex_extern_trend.csv", 1, 2, "roll (extern)"),
]


def las(fil, namn_kol, antal_kol):
    """Returnerar {datum: {namn: antal}}. Sista raden vinner vid dubbletter."""
    per_dag = {}
    with open(fil, encoding="utf-8-sig") as f:
        rader = list(csv.reader(f, delimiter=";"))
    for rad in rader[1:]:
        if len(rad) <= max(namn_kol, antal_kol):
            continue
        try:
            antal = int(rad[antal_kol])
        except ValueError:
            continue
        per_dag.setdefault(rad[0], {})[rad[namn_kol]] = antal
    return per_dag


def main():
    idag = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    fel = []
    for fil, namn_kol, antal_kol, typ in KONTROLLER:
        per_dag = las(fil, namn_kol, antal_kol)
        if idag not in per_dag:
            fel.append(f"{fil}: inga rader för {idag}")
            continue
        tidigare = [d for d in per_dag if d < idag]
        if not tidigare:
            print(f"{fil}: ingen föregående dag att jämföra mot, hoppar över")
            continue
        igar = max(tidigare)
        nu = per_dag[idag]
        for namn, v_igar in per_dag[igar].items():
            if v_igar > TROSKEL and nu.get(namn, 0) == 0:
                fel.append(f"{fil}: {typ} '{namn}' har 0 annonser {idag} "
                           f"men hade {v_igar} {igar}")
        print(f"{fil}: {len(nu)} poster {idag} jämförda mot {igar}")

    if fel:
        print()
        print("NOLLKONTROLL: körningen stoppas före push. Inget har sparats i main.")
        for rad in fel:
            print(f"::error::{rad}")
        print("Troligen ett tomt svar från AF:s API. Starta om körningen senare "
              "(Run workflow). Är nollan riktig: kryssa i 'hoppa_nollkontroll'.")
        sys.exit(1)
    print("Nollkontroll OK.")


if __name__ == "__main__":
    main()
