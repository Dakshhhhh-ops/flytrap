"""Cologne 'Sag's uns' Open311 reports, service 'Wilder Muell' -> raw/de_cologne.csv"""
SOURCE_NAME = "Stadt Koeln - Sag's uns (Open311 GeoReport v2)"
SOURCE_URL = "https://sags-uns.stadt-koeln.de/georeport/v2/requests.json"
LICENCE = "Datenlizenz Deutschland - Zero - Version 2.0 (dl-zero-de/2.0)"
LICENCE_URL = "https://www.offenedaten-koeln.de/dataset/sags-uns-anliegenmanagement-koeln"
CATEGORY_FILTER = "service_code=1.1 'Wilder Muell' (household/bulky waste dumped on streets, at bring-bank containers, in open land); last 24 months"
NOTES = "Open311 has no explicit closing time: 'closed' = updated_datetime when status is closed (may be a batch update, e.g. many records share one timestamp). Some citizen reports in this category are about overflowing bins. Descriptions/photos not stored."
import csv, json, os, time, urllib.parse, urllib.request, datetime
OUT = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "raw" / "de_cologne.csv")
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]

def get(url):
    for i in range(5):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python-urllib"}), timeout=120))
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            time.sleep(30 * (i + 1))
    raise RuntimeError("rate limited")

def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    since = (now - datetime.timedelta(days=730)).strftime("%Y-%m-%dT00:00:00Z")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    seen, page = set(), 1
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLS)
        while len(seen) < 200000:
            q = urllib.parse.urlencode({"service_code": "1.1", "start_date": since,
                                        "end_date": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "page": page})
            rows = get(SOURCE_URL + "?" + q)
            new = 0
            for r in rows:
                sid = r["service_request_id"]
                if sid in seen: continue
                seen.add(sid); new += 1
                st = r.get("status") or ""
                w.writerow(["DE", "Cologne", sid, r["requested_datetime"], r.get("updated_datetime") or "" if st == "closed" else "",
                            r.get("lat") or "", r.get("long") or "", r.get("address_string") or "", r.get("service_name") or "", st])
            if not rows or not new: break
            page += 1; time.sleep(1)
    print("rows", len(seen), "pages", page)

if __name__ == "__main__":
    main()
