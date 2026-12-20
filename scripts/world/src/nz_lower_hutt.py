"""Te Awa Kairangi / Hutt River Trail (Wellington region, NZ) ranger-logged rubbish dumping -> raw/nz_lower_hutt.csv"""
import csv, datetime, json, pathlib, re, time, urllib.parse, urllib.request

SOURCE_NAME = "Greater Wellington Regional Council, Hutt River Trail rubbish dumping 2022-2023 and 2023-2024 (River Rangers)"
SOURCE_URL = "https://services2.arcgis.com/RS7BXJAO6ksvblJm/arcgis/rest/services"
LICENCE = "unclear (item licence field only says 'Acknowledge source: Greater Wellington, Te Awa Kairangi Hutt River Rangers')"
LICENCE_URL = "https://www.arcgis.com/home/item.html?id=99dd69b68c5e45b5937e30ed7095fbcd"
CATEGORY_FILTER = r"rubbish|tyres"  # regex on the incident type; graffiti, vandalism, cars, camps, biohazard excluded
NOTES = ("Logged by river rangers on patrol along the Hutt River trail (Lower/Upper Hutt), not citizen reports. "
         "Date is day only. No closing date or status. Small source: Jan 2022 - Jul 2024.")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
OUT = pathlib.Path(__file__).resolve().parents[1] / "raw" / "nz_lower_hutt.csv"
LAYERS = [("Fly_Tipping_2022_to_2023", "FID", "Date_2", "Type", "GlobalID"),
          ("Fly Tipping 2023 to 2024", "OBJECTID", "Date_1", "TYPE_1", "GlobalID")]

rows = {}
for service, oid, date_f, type_f, id_f in LAYERS:
    last = -1
    while True:
        q = urllib.parse.urlencode({"where": f"{oid} > {last}", "outFields": f"{oid},{date_f},{type_f},{id_f}",
                                    "orderByFields": oid, "outSR": 4326, "f": "json", "resultRecordCount": 1000})
        url = f"{SOURCE_URL}/{urllib.parse.quote(service)}/FeatureServer/0/query?{q}"
        feats = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python-urllib"}), timeout=60))["features"]
        if not feats:
            break
        for f in feats:
            a, g = f["attributes"], f.get("geometry") or {}
            last = a[oid]
            kind = (a[type_f] or "").strip()
            if not re.search(CATEGORY_FILTER, kind, re.I) or not a[date_f] or "x" not in g:
                continue
            # dates are stored as NZ midnight in UTC; +12h lands on the right local day in both NZST and NZDT
            day = (datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=a[date_f] + 12 * 3600_000)).date()
            if day.year < 2020:  # placeholder 1899 dates
                continue
            rows[a[id_f]] = ["NZ", "Lower Hutt", a[id_f], day.isoformat(), "", round(g["y"], 6), round(g["x"], 6),
                             "Te Awa Kairangi / Hutt River Trail", kind, ""]
        time.sleep(1)
rows = sorted(rows.values(), key=lambda r: r[3])
assert rows, "no rows"
with OUT.open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([COLS, *rows])
print(len(rows), rows[0][3], rows[-1][3])
