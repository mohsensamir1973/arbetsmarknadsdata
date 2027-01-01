"""
platsbanken_index.py – totalen för hela Platsbanken, per dag

Sparar en rad per dag med totalt antal annonser på Arbetsförmedlingen, plus
uppdelning per yrkesområde (AF:s occupation-field) och per län. Ger
sammanhanget för de 9 signalrollerna och de 30 bolagen: hur stor del av
Platsbanken det är, och om marknaden som helhet rör sig åt samma håll.

Hämtar bara räknetal (limit=0), inga annonser. En fråga per kategori och
period: (1 + 21 + 21) x 3 = 129 API-anrop per körning.

Skriver till: platsbanken_trend.csv
  Datum;Niva;Namn;Concept_id;Aktiva;Nya 7 dagar;Nya 30 dagar
  Niva = Totalt | Yrkesomrade | Lan

Körs automatiskt i slutet av arbetsmarknadsindex.py. Kan också köras själv:
  python platsbanken_index.py
Om dagens datum redan finns i filen hoppar skriptet över (ingen dubbelrad).
"""

import csv
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

FIL = "platsbanken_trend.csv"
API = "https://jobsearch.api.jobtechdev.se/search"
TIMEOUT = 60

SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE

KOLUMNER = ["Datum", "Niva", "Namn", "Concept_id", "Aktiva", "Nya 7 dagar", "Nya 30 dagar"]


def _anrop(params: list) -> dict:
    url = f"{API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=SSL_CONTEXT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            svar = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            svar = ""
        raise RuntimeError(f"HTTP {e.code} för {url}\n    Svar från AF: {svar}") from None


# Kategorierna hämtas en och en med filter (occupation-field / region) och
# limit=0, så att varje siffra är API:ets exakta totalantal för just den
# kategorin. Tidigare användes API:ets "stats"-uppdelning, men den gav
# inkonsekventa svar: värden som hamnade på fel kategori och kategorier som
# saknades (och då sparades som 0). Rättat 7 dec 2026.
YRKESOMRADEN = {
    "6Hq3_tKo_V57": "Yrken med teknisk inriktning", "9puE_nYg_crq": "Kultur, media, design",
    "ASGV_zcE_bWf": "Transport, distribution, lager", "E7hm_BLq_fqZ": "Säkerhet och bevakning",
    "GazW_2TU_kJw": "Yrken med social inriktning", "MVqp_eS8_kDZ": "Pedagogik",
    "NYW6_mP6_vwf": "Hälso- och sjukvård", "PaxQ_o1G_wWH": "Hantverk",
    "RPTn_bxG_ExZ": "Försäljning, inköp, marknadsföring", "ScKy_FHB_7wT": "Hotell, restaurang, storhushåll",
    "Uuf1_GMh_Uvw": "Kropps- och skönhetsvård", "VuuL_7CH_adj": "Naturbruk",
    "X82t_awd_Qyc": "Administration, ekonomi, juridik", "apaJ_2ja_LuF": "Data/IT",
    "bH5L_uXD_ZAX": "Militära yrken", "bh3H_Y3h_5eD": "Chefer och verksamhetsledare",
    "j7Cq_ZJe_GkT": "Bygg och anläggning", "kJeN_wmw_9wX": "Naturvetenskap",
    "wTEr_CBC_bqh": "Industriell tillverkning", "whao_Q6A_ScE": "Sanering och renhållning",
    "yhCP_AqT_tns": "Installation, drift, underhåll",
}
LAN = {
    "65Ms_7r1_RTG": "Jämtlands län", "9QUH_2bb_6Np": "Kalmar län", "9hXe_F4g_eTG": "Norrbottens län",
    "CaRE_1nn_cSU": "Skåne län", "CifL_Rzy_Mku": "Stockholms län", "DQZd_uYs_oKb": "Blekinge län",
    "EVVp_h6U_GSZ": "Värmlands län", "G6DV_fKE_Viz": "Västmanlands län", "K8iD_VQv_2BA": "Gotlands län",
    "MtbE_xWT_eMi": "Jönköpings län", "NvUF_SP1_1zo": "Västernorrlands län", "g5Tt_CAV_zBd": "Västerbottens län",
    "oDpK_oZ2_WYt": "Dalarnas län", "oLT3_Q9p_3nn": "Östergötlands län", "s93u_BEb_sx2": "Södermanlands län",
    "tF3y_MF9_h5G": "Kronobergs län", "wjee_qH2_yb6": "Hallands län", "xTCk_nT5_Zjm": "Örebro län",
    "zBon_eET_fFU": "Uppsala län", "zdoY_6u5_Krt": "Västra Götalands län", "zupA_8Nt_xcD": "Gävleborgs län",
}
FORSOK = 4

# Spärr mot felaktiga men giltiga svar: AF har ibland svarat med en bråkdel av
# det riktiga antalet (t.ex. 351 i stället för cirka 7 000). Normalt ändras en
# kategori med minst 200 annonser högst cirka 25 % på ett dygn.
MINSTA_BAS = 200        # mindre kategorier svänger för mycket för en gräns
LAGSTA_KVOT = 0.7       # under 70 % av senast sparade värdet räknas som fel
GILTIG_DAGAR = 3        # efter 3 dagar godtas en ny nivå, så att inget fastnar


def _tidigare(datum: str) -> dict:
    """Senast sparade antal aktiva per (Niva, Namn), högst GILTIG_DAGAR gammalt."""
    if not os.path.exists(FIL):
        return {}
    grans = (datetime.strptime(datum, "%Y-%m-%d") - timedelta(days=GILTIG_DAGAR)).strftime("%Y-%m-%d")
    senast = {}
    with open(FIL, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            if grans <= r["Datum"] < datum and r["Aktiva"].isdigit():
                senast[(r["Niva"], r["Namn"])] = int(r["Aktiva"])  # filen är i datumordning
    return senast


def _orimligt(ny: int, tidigare) -> bool:
    return tidigare is not None and tidigare >= MINSTA_BAS and ny < LAGSTA_KVOT * tidigare


def _kontrollerat(extra: list, tidigare):
    """Som _antal, men frågar en gång till vid orimligt lågt svar. None om det står sig."""
    n = _antal(extra)
    if n is not None and _orimligt(n, tidigare):
        time.sleep(30)
        n = _antal(extra)
        if n is not None and _orimligt(n, tidigare):
            print(f"  OBS: orimligt lågt svar ({extra}): {n}, senast sparat {tidigare}. Sparas inte.")
            return None
    return n


def _antal(extra: list):
    """Totalantal för ett filter. Försöker igen vid fel; None om alla försök misslyckas."""
    for i in range(FORSOK):
        try:
            data = _anrop([("limit", 0)] + extra)
            n = data.get("total", {}).get("value")
            if isinstance(n, int):
                return n
            raise RuntimeError(f"inget totalantal i svaret (nycklar: {list(data.keys())})")
        except Exception as e:
            if i == FORSOK - 1:
                print(f"  OBS: gav upp efter {FORSOK} försök ({extra}): {e}")
                return None
            time.sleep(2 ** (i + 1))


def _redan_kord(datum: str) -> bool:
    if not os.path.exists(FIL):
        return False
    with open(FIL, encoding="utf-8-sig") as f:
        return any(rad.startswith(datum + ";") for rad in f)


def kor() -> None:
    datum = datetime.now().strftime("%Y-%m-%d")
    print()
    print(f"  platsbanken_index.py – {datum}")
    if _redan_kord(datum):
        print(f"  {FIL} har redan rader för {datum}, hoppar över.")
        return

    nu = datetime.now(timezone.utc)
    sju = (nu - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    trettio = (nu - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S")

    perioder = [[], [("published-after", sju)], [("published-after", trettio)]]
    forra = _tidigare(datum)
    totalt = [_kontrollerat(perioder[0], forra.get(("Totalt", "Platsbanken")))]
    totalt += [_antal(p) for p in perioder[1:]]
    if None in totalt:
        raise RuntimeError("Kunde inte hämta totalen för Platsbanken, inget sparat.")
    rader = [[datum, "Totalt", "Platsbanken", "", *totalt]]
    saknas = []
    for niva, param, katalog in (("Yrkesomrade", "occupation-field", YRKESOMRADEN), ("Lan", "region", LAN)):
        tmp = []
        for cid, namn in katalog.items():
            varden = [_kontrollerat([(param, cid)], forra.get((niva, namn)))]
            varden += [_antal([(param, cid)] + p) for p in perioder[1:]]
            if None in varden:
                saknas.append(namn)  # hellre ingen rad än en felaktig nolla
                continue
            tmp.append([datum, niva, namn, cid, *varden])
        rader += sorted(tmp, key=lambda r: -r[4])

    ny_fil = not os.path.exists(FIL)
    with open(FIL, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if ny_fil:
            w.writerow(KOLUMNER)
        w.writerows(rader)

    print(f"  Totalt aktiva annonser: {totalt[0]:,}".replace(",", " "))
    print(f"  Nya senaste 7 dagarna:  {totalt[1]:,}".replace(",", " "))
    print(f"  Rader: {len(rader)} (1 total + {len(YRKESOMRADEN)} yrkesområden + {len(LAN)} län)")
    if saknas:
        print(f"  OBS: hoppade över {len(saknas)} kategorier efter upprepade fel: {', '.join(saknas)}")
    print(f"  Sparat: {FIL}")


if __name__ == "__main__":
    kor()
