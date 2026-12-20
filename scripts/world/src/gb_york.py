"""City of York fly-tipping incidents (CRM) -> raw/gb_york.csv"""
SOURCE_NAME = "City of York Council - Fly-tipping All Incidents (CRM_incidents layer 29)"
SOURCE_URL = "https://data-cyc.opendata.arcgis.com/datasets/f960e64feb66433999166dedef1b7a9b_29"
LICENCE = "Open Government Licence v3.0 (plus OS derived-data notice)"
LICENCE_URL = "https://data-cyc.opendata.arcgis.com/datasets/f960e64feb66433999166dedef1b7a9b_29/about"
CATEGORY_FILTER = "all records (ProductID = 'Fly-tipping'); CategoryId = waste type; Date_Created in last 24 months"
NOTES = "Excludes incidents created in last 14 days. Empty closed = unresolved. No address published; coordinates from British National Grid returned by the server as WGS84 (outSR=4326). No status field."
import csv, json, os, time, urllib.parse, urllib.request, datetime
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "gb_york.csv")
BASE = "https://maps.york.gov.uk/arcgis/rest/services/Public/CRM_incidents/MapServer/29/query"
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]

def iso(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ms else ""

def main():
    since = (datetime.date.today() - datetime.timedelta(days=730)).isoformat()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    seen, off = set(), 0
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        while len(seen) < 200000:
            q = urllib.parse.urlencode({"where": "Date_Created >= DATE '%s'" % since, "outFields": "ReferenceNumber,ProductID,CategoryId,Date_Created,Date_Closed",
                                        "outSR": 4326, "orderByFields": "OBJECTID", "resultOffset": off, "resultRecordCount": 1000, "f": "json"})
            d = json.load(urllib.request.urlopen(urllib.request.Request(BASE + "?" + q, headers={"User-Agent": "python-urllib"}), timeout=120))
            feats = d.get("features", [])
            for ft in feats:
                a, g = ft["attributes"], ft.get("geometry") or {}
                if a["ReferenceNumber"] in seen: continue
                seen.add(a["ReferenceNumber"])
                try:
                    lat, lon = round(float(g["y"]), 6), round(float(g["x"]), 6)
                    if lat != lat: lat = lon = ""  # NaN geometry
                except (KeyError, TypeError, ValueError):
                    lat = lon = ""
                w.writerow(["GB", "York", a["ReferenceNumber"], iso(a["Date_Created"]), iso(a["Date_Closed"]),
                            lat, lon, "", "%s / %s" % (a["ProductID"], a["CategoryId"]), ""])
            if not feats: break
            off += len(feats); time.sleep(1)
    print("rows", len(seen))

if __name__ == "__main__":
    main()
