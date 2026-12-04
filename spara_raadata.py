"""
spara_raadata.py
================
Fristående testscript – rör INTE befintliga scripts, CSV-filer, GitHub eller Task Scheduler.
Sparar råa annonsdata för Systemutvecklare lokalt till:
  raw_data/YYYY/MM/DD/systemutvecklare.json

Kör manuellt: python spara_raadata.py
"""

import json
import os
import ssl
import urllib.request
import urllib.parse
from datetime import datetime

# SSL-kontext som ignorerar certifikatvalidering (samma lösning som arbetsmarknadsindex.py)
SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE

# ── Konfiguration ────────────────────────────────────────────────────
ROLL = "systemutvecklare"
OCCUPATION_GROUP_ID = "DJh5_yyF_hEM"   # Systemutvecklare/Programmerare
MAX_ANNONSER = 2000                      # Högre än tillgängligt – hämtar alltid alla
BASEDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw_data")
API_URL = "https://jobsearch.api.jobtechdev.se/search"

# ── Hjälpfunktioner ──────────────────────────────────────────────────
def hämta_sida(offset: int, limit: int = 100) -> dict:
    params = urllib.parse.urlencode({
        "occupation-group": OCCUPATION_GROUP_ID,
        "limit": limit,
        "offset": offset,
        "country": "i46j_HmG_v64",  # Sverige
    })
    url = f"{API_URL}?{params}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30, context=SSL_CONTEXT) as resp:
        return json.loads(resp.read().decode("utf-8"))

def spara(data: dict, datum: str) -> str:
    år, månad, dag = datum[:4], datum[5:7], datum[8:10]
    mapp = os.path.join(BASEDIR, år, månad, dag)
    os.makedirs(mapp, exist_ok=True)
    filväg = os.path.join(mapp, f"{ROLL}.json")
    with open(filväg, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return filväg

# ── Huvudlogik ───────────────────────────────────────────────────────
def main():
    datum = datetime.now().strftime("%Y-%m-%d")
    tid = datetime.now().strftime("%H:%M:%S")
    print(f"\n{'='*60}")
    print(f"  spara_raadata.py – {datum} {tid}")
    print(f"  Roll: {ROLL} | Max: {MAX_ANNONSER} annonser")
    print(f"{'='*60}")

    # Hämta första sidan för att få total antal
    print("\n  Hämtar metadata...")
    första = hämta_sida(offset=0, limit=1)
    totalt_tillgängliga = första.get("total", {}).get("value", 0)
    print(f"  Totalt tillgängliga annonser: {totalt_tillgängliga}")
    print(f"  Hämtar max {MAX_ANNONSER} annonser...")

    # Hämta annonser i sidor om 100
    alla_hits = []
    offset = 0
    limit = 100
    while len(alla_hits) < MAX_ANNONSER:
        att_hämta = min(limit, MAX_ANNONSER - len(alla_hits))
        try:
            svar = hämta_sida(offset=offset, limit=att_hämta)
            hits = svar.get("hits", [])
            if not hits:
                break
            alla_hits.extend(hits)
            print(f"  Hämtat {len(alla_hits)} annonser...", end="\r")
            offset += att_hämta
        except Exception as e:
            print(f"\n  API-fel vid offset {offset}: {e}")
            break

    print(f"\n  Hämtning klar: {len(alla_hits)} annonser")

    # Kontrollera om annonstext finns
    med_text = sum(1 for h in alla_hits if h.get("description", {}).get("text"))
    med_text_html = sum(1 for h in alla_hits if h.get("description", {}).get("text_formatted"))
    print(f"\n  Annonstext (text):           {med_text} av {len(alla_hits)} annonser")
    print(f"  Annonstext (text_formatted): {med_text_html} av {len(alla_hits)} annonser")

    # Unika annons-ID
    ids = [h.get("id") for h in alla_hits if h.get("id")]
    unika_ids = len(set(ids))
    print(f"  Unika annons-ID:             {unika_ids}")

    # Bygg output-struktur
    output = {
        "metadata": {
            "datum": datum,
            "tid": tid,
            "roll": ROLL,
            "occupation_group_id": OCCUPATION_GROUP_ID,
            "totalt_tillgängliga": totalt_tillgängliga,
            "hämtade": len(alla_hits),
            "max_gräns": MAX_ANNONSER,
            "med_annonstext": med_text,
            "unika_ids": unika_ids,
        },
        "hits": alla_hits,
    }

    # Spara
    filväg = spara(output, datum)
    filstorlek_kb = os.path.getsize(filväg) / 1024
    filstorlek_mb = filstorlek_kb / 1024

    print(f"\n  Sparat till: {filväg}")
    print(f"  Filstorlek:  {filstorlek_kb:.0f} KB ({filstorlek_mb:.2f} MB)")
    print(f"\n{'='*60}")
    print(f"  Klar.")
    print(f"{'='*60}\n")

if __name__ == "__main__":
    main()
