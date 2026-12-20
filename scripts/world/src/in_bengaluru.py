"""Bengaluru (India) garbage-dump grievances -> raw/in_bengaluru.csv"""
import csv, gzip, io, pathlib, urllib.request

SOURCE_NAME = "BBMP Citizen Grievances (Sahaaya 2.0), compiled by Vonter/bbmp-citizen-grievances"
SOURCE_URL = "https://raw.githubusercontent.com/Vonter/bbmp-citizen-grievances/main/data/citizen-grievances.csv.gz"
LICENCE = "ODbL 1.0 (database, granted by the compiler); README says some individual contents are under copyright by BBMP"
LICENCE_URL = "https://github.com/Vonter/bbmp-citizen-grievances#license"
CATEGORY_FILTER = {
    "Garbage dump", "Garbage dumping in vacant sites", "Dumping of garbage into lake",
    "Dumping of construction & Demolition waste in to lake", "Debris Removal / Construction Material",
}
NOTES = ("Third-party compilation of the public BBMP status portal. Location is WARD ONLY (ward + zone in address), "
         "no coordinates. No closing date published, only a status. Most recent 200,000 rows are kept. "
         "Rows with placeholder (1900) or future (2048) dates are dropped. Staff names and remarks are not stored.")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]
OUT = pathlib.Path(__file__).resolve().parents[1] / "raw" / "in_bengaluru.csv"

req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "python-urllib"})
data = urllib.request.urlopen(req, timeout=300).read()
rows, seen = [], set()
for r in csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(data)), encoding="utf-8")):
    when, ward = r["Grievance Date"], r["Ward Name"].strip()
    if r["Sub Category"] not in CATEGORY_FILTER or not ward or not "2020" <= when[:4] <= "2026":
        continue
    if r["Complaint ID"] in seen:
        continue
    seen.add(r["Complaint ID"])
    address = ", ".join(x for x in ("Ward: " + ward, r["Zone Name"].strip() and "Zone: " + r["Zone Name"].strip()) if x)
    rows.append(["IN", "Bengaluru", r["Complaint ID"], when.replace(" ", "T"), "", "", "", address,
                 r["Sub Category"], r["Grievance Status"]])
rows = sorted(rows, key=lambda x: x[3])[-200_000:]
assert rows, "no rows"
with OUT.open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([COLS, *rows])
print(len(rows), rows[0][3], rows[-1][3])
