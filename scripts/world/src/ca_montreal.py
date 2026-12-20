"""Montreal 3-1-1 requests: illegal dumping (depot illegal / depot sauvage)."""
import csv, io, os, urllib.request
from datetime import date, timedelta

SOURCE_NAME = "Demandes de services citoyennes (Requetes 311) - Ville de Montreal"
SOURCE_URL = "https://donnees.montreal.ca/dataset/requete-311"
LICENCE = "CC BY 4.0"
LICENCE_URL = "https://donnees.montreal.ca/dataset/requete-311"
CATEGORY_FILTER = ["Depot illegal - Dechets", "Depot illegal dechet - ruelle", "Depot sauvage - Domaine public",
                   "Depot sauvage - Terrain prive"] + ["NATURE in (Requete, Plainte); 'Information' calls excluded"]
NOTES = ("Montreal 311 requests. closed = DATE_DERNIER_STATUT when DERNIER_STATUT is a terminal state (Terminee/Refusee/Annulee); "
         "otherwise empty. Coordinates as published (WGS84), geocoded from address/intersection; postal code and street name "
         "are published but not house number, so address = street (+ intersection) only.")

URL = "https://donnees.montreal.ca/dataset/5866f832-676d-4b07-be6a-e99c21eb17e4/resource/2cfa0e06-9be4-49a6-b7f1-ee9f2363a872/download/requetes311.csv"
KEEP = {"Dépôt illégal - Déchets", "Dépôt illégal déchet - ruelle", "Dépôt sauvage - Domaine public", "Dépôt sauvage - Terrain privé"}
NATURES = {"Requete", "Plainte"}
TERMINAL = ("Terminée", "Refusée", "Annulée", "Fermée")
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "ca_montreal.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
MAX_ROWS = 200_000

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    cutoff = (date.today() - timedelta(days=730)).isoformat()
    rows, seen = [], set()
    req = urllib.request.Request(URL, headers={"User-Agent": "python-urllib"})
    with urllib.request.urlopen(req, timeout=900) as r:
        for rec in csv.DictReader(io.TextIOWrapper(r, encoding="utf-8-sig", errors="replace")):
            if rec["ACTI_NOM"] not in KEEP or rec["NATURE"] not in NATURES:
                continue
            opened, sid = rec["DDS_DATE_CREATION"].strip(), rec["ID_UNIQUE"].strip()
            if opened[:10] < cutoff or not sid or sid in seen:
                continue
            seen.add(sid)
            st = rec["DERNIER_STATUT"].strip()
            closed = rec["DATE_DERNIER_STATUT"].strip() if st.startswith(TERMINAL) else ""
            street = rec["RUE"].strip() or " / ".join(x.strip() for x in (rec["RUE_INTERSECTION1"], rec["RUE_INTERSECTION2"]) if x.strip())
            addr = f"{street}, {rec['ARRONDISSEMENT'].strip()}, Montreal" if street else ""
            rows.append(dict(country="CA", city="Montreal", source_id=sid, opened=opened, closed=closed,
                             lat=rec["LOC_LAT"].strip(), lon=rec["LOC_LONG"].strip(), address=addr,
                             category=f"{rec['ACTI_NOM']} ({rec['NATURE']})", status=st))
    rows.sort(key=lambda r: r["opened"], reverse=True)
    rows = rows[:MAX_ROWS]
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    print(len(rows), "rows ->", OUT)

if __name__ == "__main__":
    main()
