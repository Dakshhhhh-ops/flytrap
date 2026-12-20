"""New York and San Francisco dumping reports in the common format. Writes raw/us_newyork.csv and raw/us_sanfrancisco.csv."""
import csv, io, urllib.parse, urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "raw"
SOURCES = [
    {"file": "us_newyork", "city": "New York", "url": "https://data.cityofnewyork.us/resource/erm2-nwe9.csv",
     "licence": "NYC Open Data terms of use", "licence_url": "https://opendata.cityofnewyork.us/overview/",
     "select": "unique_key as source_id,created_date as opened,closed_date as closed,latitude as lat,longitude as lon,"
               "incident_address as address,descriptor as category,status",
     "where": "complaint_type='Illegal Dumping' and created_date>='2024-12-01' and created_date<'2026-12-01'"},
    {"file": "us_sanfrancisco", "city": "San Francisco", "url": "https://data.sf.gov/resource/vw6y-z8j6.csv",
     "licence": "ODC-PDDL 1.0", "licence_url": "https://data.sf.gov/d/vw6y-z8j6",
     "select": "service_request_id as source_id,requested_datetime as opened,closed_date as closed,lat,long as lon,"
               "address,service_details as category,status_description as status",
     "where": "agency_responsible='Recology - Abandoned' and requested_datetime>='2024-12-01' and requested_datetime<'2026-12-01'"}]
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]

for s in SOURCES:
    q = urllib.parse.urlencode({"$select": s["select"], "$where": s["where"], "$order": "source_id", "$limit": "500000"})
    with urllib.request.urlopen(f"{s['url']}?{q}", timeout=400) as r:
        rows = list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))
    with open(RAW / f"{s['file']}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS); w.writeheader()
        w.writerows({"country": "US", "city": s["city"], **r} for r in rows)
    print(s["city"], len(rows))
