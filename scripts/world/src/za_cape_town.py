"""Cape Town (South Africa) illegal dumping service requests -> raw/za_cape_town.csv"""
import csv, datetime, json, pathlib, time, urllib.parse, urllib.request

SOURCE_NAME = "City of Cape Town, Service Requests Jan 2023 to Present (SAP C3 notifications)"
SOURCE_URL = "https://services6.arcgis.com/nyYfO9SxHU2ChQd9/arcgis/rest/services/schema_jan2023_iso/FeatureServer/0"
LICENCE = "City of Cape Town Open Data terms of use (own terms, no standard licence named)"
LICENCE_URL = "https://www.capetown.gov.za/General/Terms-of-use-open-data"
CATEGORY_FILTER = ["Illegal Dumping", "(DO NOT USE) Illegal Dumping", "Dumping on Parks",
                   "DO NOT USE (Illegal Dumping - Rec&Park)", "Nature Reserve - Illegal dumping",
                   "Informal Settlements-Dumping"]
NOTES = ("C3_Complaint_Type is the category. Only rows with coordinates are kept (rest has suburb only). "
         "Address holds suburb, no street. Opened is date-only in practice (00:00). Status is not published; "
         "closed = CompletedDT. ~1% of closed dates precede opened. Month gaps: 2025-01, 2025-09 and 2026-10/11 are "
         "nearly empty in the source, and many recent records have no coordinates yet.")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
OUT = pathlib.Path(__file__).resolve().parents[1] / "raw" / "za_cape_town.csv"
FIELDS = "ObjectId,Notification,C3_Complaint_Type,Suburb_Clean,Latitude,Longitude,CreatedOnDT,CompletedDT"


def query(**params):
    body = urllib.parse.urlencode(dict(params, f="json", returnGeometry="false")).encode()
    req = urllib.request.Request(SOURCE_URL + "/query", body, {"User-Agent": "python-urllib"})
    for attempt in range(5):
        try:
            data = json.load(urllib.request.urlopen(req, timeout=120))
            if "error" not in data:
                return data
            print(data["error"])
        except OSError as e:
            print(e)
        time.sleep(10 * 2 ** attempt)
    raise SystemExit("source keeps failing")


def iso(ms):
    if not ms or ms < 0:  # source uses 1677-09-21 as a "no date" sentinel
        return ""
    return (datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=ms)).isoformat(timespec="seconds")


where = "Latitude < -30 AND C3_Complaint_Type IN (%s)" % ",".join("'%s'" % c for c in CATEGORY_FILTER)
rows, last = {}, -1
while len(rows) < 200_000:
    page = query(where=f"{where} AND ObjectId > {last}", outFields=FIELDS, orderByFields="ObjectId",
                 resultRecordCount=2000)["features"]
    if not page:
        break
    for a in (f["attributes"] for f in page):
        last = a["ObjectId"]
        if a["CreatedOnDT"]:
            done = iso(a["CompletedDT"])
            rows[a["Notification"]] = ["ZA", "Cape Town", a["Notification"], iso(a["CreatedOnDT"]), done,
                                       a["Latitude"], a["Longitude"], a["Suburb_Clean"] or "",
                                       a["C3_Complaint_Type"], ""]
    time.sleep(1)
rows = sorted(rows.values(), key=lambda r: r[3])
assert rows, "no rows"
with OUT.open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([COLS, *rows])
print(len(rows), rows[0][3], rows[-1][3])
