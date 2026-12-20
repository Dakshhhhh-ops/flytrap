"""Paris 'Dans ma rue' abandoned-object reports -> raw/fr_paris.csv"""
SOURCE_NAME = "Ville de Paris - Dans ma rue (anomalies signalees)"
SOURCE_URL = "https://opendata.paris.fr/explore/dataset/dans-ma-rue/"
LICENCE = "ODbL 1.0"
LICENCE_URL = "https://opendata.paris.fr/explore/dataset/dans-ma-rue/information/"
CATEGORY_FILTER = "type='Objets abandonnes' AND soustype = encombrants (bulky items); datedecl in the last 15 months"
NOTES = "No closing date or status published. Date is day-level. Address is a geocoded street address."
import csv, json, os, time, urllib.parse, urllib.request, datetime
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "fr_paris.csv")
SUBTYPES = ["Autres objets encombrants abandonnés"]  # bulky items only: all four types are too many for one export
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]

def main():
    since = (datetime.date.today() - datetime.timedelta(days=456)).isoformat()
    where = "type=\"Objets abandonnés\" AND soustype IN (%s) AND datedecl>=date'%s'" % (
        ",".join('"%s"' % s for s in SUBTYPES), since)
    q = urllib.parse.urlencode({"where": where, "select": "id_dmr,datedecl,adresse,soustype,geo_point_2d",
                                "order_by": "datedecl desc", "limit": -1})
    url = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/dans-ma-rue/exports/json?" + q
    data = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python-urllib"}), timeout=900))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    seen = set()
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        for r in data:
            if r["id_dmr"] in seen: continue
            seen.add(r["id_dmr"]); g = r.get("geo_point_2d") or {}
            w.writerow(["FR", "Paris", r["id_dmr"], r["datedecl"], "", g.get("lat", ""), g.get("lon", ""),
                        r.get("adresse") or "", r["soustype"], ""])
    print("rows", len(seen))

if __name__ == "__main__":
    main()
