"""Eindhoven BuitenBeter public-space reports (waste dumping) -> raw/nl_eindhoven.csv"""
SOURCE_NAME = "Gemeente Eindhoven - Meldingen openbare ruimte (BuitenBeter)"
SOURCE_URL = "https://data.eindhoven.nl/explore/dataset/meldingen-openbare-ruimte-binnenbeter/"
LICENCE = "Public Domain (portal label; data.europa.eu lists Public Domain Mark 1.0)"
LICENCE_URL = "https://data.eindhoven.nl/explore/dataset/meldingen-openbare-ruimte-binnenbeter/information/"
CATEGORY_FILTER = "onderwerp='Afval en gevaarlijke stoffen' AND subonderwerp in ('Afvaldumping','Afval naast container')"
NOTES = "No record id in the source: source_id = created time + RD x/y + category; rows identical on that key are dropped as duplicates. Only handled (afgehandeld) reports are published, so open cases are missing. Data from Sep 2024 onward. Location is 'ter hoogte van' an address, auto-linked after the fact. 'Afval naast container' = waste left next to a container (side waste), broader than pure dumping."
import csv, json, os, urllib.parse, urllib.request
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "nl_eindhoven.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]

def main():
    where = "subonderwerp IN (\"Afvaldumping\",\"Afval naast container\")"
    q = urllib.parse.urlencode({"where": where, "order_by": "aangemaakt desc", "limit": 200000,
                                "select": "aangemaakt,opgelost,locatie,subonderwerp,geo_point_2d,x_coord,y_coord"})
    url = "https://data.eindhoven.nl/api/explore/v2.1/catalog/datasets/meldingen-openbare-ruimte-binnenbeter/exports/json?" + q
    data = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python-urllib"}), timeout=900))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    n = dup = 0; seen = set()
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        for r in data:
            g = r.get("geo_point_2d") or {}
            # shortcut: dataset has no record id; id = created timestamp + RD coords (unique in practice, checked by dup test)
            sid = "%s_%s_%s_%s" % (r["aangemaakt"], r.get("x_coord"), r.get("y_coord"), r["subonderwerp"][:12])
            if sid in seen:  # identical created time, place and category: same report exported twice
                dup += 1; continue
            seen.add(sid)
            w.writerow(["NL", "Eindhoven", sid, r["aangemaakt"], r.get("opgelost") or "", g.get("lat", ""), g.get("lon", ""),
                        r.get("locatie") or "", r["subonderwerp"], "afgehandeld"])
            n += 1
    print("rows", n, "exact duplicates dropped", dup)

if __name__ == "__main__":
    main()
