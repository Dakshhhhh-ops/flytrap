"""Basel-Stadt illegal waste deposits (Wilde Deponien) -> raw/ch_basel.csv"""
SOURCE_NAME = "Kanton Basel-Stadt - Wilde Deponien (dataset 100070)"
SOURCE_URL = "https://data.bs.ch/explore/dataset/100070/"
LICENCE = "CC BY 4.0"
LICENCE_URL = "https://data.bs.ch/explore/dataset/100070/information/"
CATEGORY_FILTER = "all records (dataset = waste deposited at unauthorised places, in non-fee bags or at the wrong time); last 24 months"
NOTES = "Reported by city cleaning staff to the waste control office, not by citizens. Coordinates snapped to SW corner of a 50x50 m grid for anonymity. Date = processing time of the report. No closing date/status. Category 'Bebbi-Sagg, falscher Sack...' = wrong/unpaid bags, broader than dumping."
import csv, json, os, urllib.parse, urllib.request, datetime
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "ch_basel.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]

def main():
    since = (datetime.date.today() - datetime.timedelta(days=730)).isoformat()
    q = urllib.parse.urlencode({"where": "bearbeitungszeit_meldung>=date'%s'" % since, "limit": 200000,
                                "order_by": "bearbeitungszeit_meldung desc"})
    url = "https://data.bs.ch/api/explore/v2.1/catalog/datasets/100070/exports/json?" + q
    data = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python-urllib"}), timeout=600))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        for r in data:
            g = r.get("geo_point_2d") or {}
            w.writerow(["CH", "Basel", r["id"], r["bearbeitungszeit_meldung"], "", g.get("lat", ""), g.get("lon", ""),
                        "", r.get("abfallkategorie") or "", ""])
    print("rows", len(data))

if __name__ == "__main__":
    main()
