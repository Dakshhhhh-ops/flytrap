"""Brussels Fix My Street illegal-dumping incidents -> raw/be_brussels.csv"""
SOURCE_NAME = "Brussels Mobility - Fix My Street incidents (WFS bm_maintenance_and_planning:fims)"
SOURCE_URL = "https://data.mobility.brussels/en/info/a609a408-4ff1-47df-a0de-d4906bb89469/"
LICENCE = "CC0"
LICENCE_URL = "https://data.mobility.brussels/en/info/a609a408-4ff1-47df-a0de-d4906bb89469/"
CATEGORY_FILTER = "category label starts with 'Propreté publique / Dépôt clandestin' (illegal dumping incl. bulky waste, green waste, chemicals, gas bottles); createddate in last 24 months"
NOTES = "Dates are day-level. Address = street name (FR) + house number. Free-text comments and photos deliberately not downloaded."
import csv, io, os, time, urllib.parse, urllib.request, datetime
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "be_brussels.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
UA = {"User-Agent": "python-urllib"}

def get(url):
    for i in range(5):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300).read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            time.sleep(30 * (i + 1))
    raise RuntimeError("rate limited")

def main():
    cats = {}
    for r in csv.reader(io.StringIO(get("https://data.mobility.brussels/data/attributevalues/?tid=fims_code_category&outputFormat=csv")), delimiter=";"):
        if len(r) >= 2 and r[1].startswith("Propreté publique / Dépôt clandestin"):
            cats[r[0]] = r[1]
    assert cats, "no dumping categories found"
    since = (datetime.date.today() - datetime.timedelta(days=730)).isoformat()
    cql = "category IN (%s) AND createddate >= '%s'" % (",".join(cats), since)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    seen, start, page = set(), 0, 10000
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        while len(seen) < 200000:
            q = urllib.parse.urlencode({"service": "WFS", "version": "1.1.0", "request": "GetFeature",
                "typeName": "bm_maintenance_and_planning:fims", "outputFormat": "csv", "srsName": "EPSG:4326",
                "propertyName": "fims_id,createddate,closeddate,category,road_fr,housenr,pccp,status,geom",
                "CQL_FILTER": cql, "sortBy": "fims_id", "startIndex": start, "maxFeatures": page})
            rows = list(csv.DictReader(io.StringIO(get("https://data.mobility.brussels/geoserver/bm_maintenance_and_planning/wfs?" + q))))
            for r in rows:
                if r["fims_id"] in seen: continue
                seen.add(r["fims_id"])
                lat = lon = ""
                if r["geom"].startswith("POINT"):
                    a, b = r["geom"][r["geom"].index("(") + 1:-1].split()
                    lon, lat = a, b  # this server returns x=lon, y=lat for EPSG:4326 (checked by bbox sanity test)
                addr = ("%s %s, %s" % (r["road_fr"], r["housenr"], r["pccp"])).strip(" ,") if r["road_fr"] else ""
                w.writerow(["BE", "Brussels", r["fims_id"], r["createddate"], r["closeddate"], lat, lon, addr,
                            cats.get(r["category"], r["category"]), r["status"]])
            if len(rows) < page: break
            start += page; time.sleep(1)
    print("rows", len(seen))

if __name__ == "__main__":
    main()
