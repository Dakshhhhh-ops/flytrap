"""What would cameras at Oakland's worst dumping spots see? An estimate from the city's public 311 reports.

    python scripts/oakland_311.py            # downloads about 10 MB, writes docs/oakland-311.json

Spots are chosen from one year of reports and scored on the following year, so they get no credit for hindsight.
Closing dates are not used: many reports are closed in bulk (1,174 on 14 October 2025), so the date is often paperwork,
not the cleanup.
Data: "Service requests received by the Oakland Call Center (OAK 311)", data.oaklandca.gov, public domain.
Daily rain: Open-Meteo historical weather, CC BY 4.0.
"""
import collections
import csv
import io
import json
import math
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

URL = "https://data.oaklandca.gov/resource/quth-gb8e.csv"
YEARS = [("2023-12", "2024-12"), ("2024-12", "2025-12"), ("2025-12", "2026-12")]  # [from, to)
RAIN_URL, RAIN_MM = "https://archive-api.open-meteo.com/v1/archive", 1.0  # one point for the whole city
OUT = Path(__file__).resolve().parents[1] / "docs" / "oakland-311.json"
M_LAT, M_LON = 111_000.0, 111_000.0 * math.cos(math.radians(37.8))  # metres per degree in Oakland


def download():
    q = {"$select": "requestid,datetimeinit,description,status,srx,sry",
         "$where": f"reqcategory='ILLDUMP' and datetimeinit >= '{YEARS[0][0]}-01' and datetimeinit < '{YEARS[-1][1]}-01'",
         "$order": "requestid", "$limit": "500000"}
    with urllib.request.urlopen(f"{URL}?{urllib.parse.urlencode(q)}", timeout=300) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def clean(rows):
    """Dumping reports only: no volunteer bag pick-ups or police clear-outs, no CANCEL (mostly duplicates)."""
    out = []
    for r in rows:
        if not r["description"].startswith("Illegal Dumping") or "OPD" in r["description"] or r["status"] == "CANCEL":
            continue
        try:  # srx and sry hold longitude and latitude; the dataset's own address point is mis-projected
            x, y = float(r["srx"]), float(r["sry"])
        except ValueError:
            x = y = 0.0
        on_map = -122.36 < x < -122.10 and 37.69 < y < 37.90
        r["xy"] = (x * M_LON, y * M_LAT) if on_map else None
        out.append(r)
    return out


def grid(points, radius):
    g = collections.defaultdict(list)
    for i, (x, y) in enumerate(points):
        g[int(x // radius), int(y // radius)].append(i)
    return g


def near(g, points, p, radius):
    cx, cy = int(p[0] // radius), int(p[1] // radius)
    return [i for a in (-1, 0, 1) for b in (-1, 0, 1) for i in g.get((cx + a, cy + b), ())
            if math.dist(points[i], p) <= radius]


def pick_spots(points, k, radius):
    """Greedy: put each camera where it sees the most reports that no earlier camera sees."""
    g = grid(points, radius)
    sees = {p: set(near(g, points, p, radius)) for p in set(points)}
    seen, spots = set(), []
    for _ in range(min(k, len(sees))):
        best = max(sees, key=lambda p: (len(sees[p] - seen), p))
        seen |= sees.pop(best)
        spots.append(best)
    return spots


def share_seen(spots, points, radius):
    g = grid(points, radius)
    return len({i for s in spots for i in near(g, points, s, radius)}) / len(points)


def download_rain(start, end):
    q = {"latitude": 37.8, "longitude": -122.22, "daily": "precipitation_sum", "timezone": "America/Los_Angeles",
         "start_date": start, "end_date": end}
    with urllib.request.urlopen(f"{RAIN_URL}?{urllib.parse.urlencode(q)}", timeout=120) as r:
        d = json.load(r)["daily"]
    return {date.fromisoformat(t) for t, mm in zip(d["time"], d["precipitation_sum"]) if (mm or 0) >= RAIN_MM}


def rained_on(rows, wet, days):
    """Share of reports with a rainy day between the report and `days` days later."""
    start = [datetime.fromisoformat(r["datetimeinit"]).date() for r in rows]
    return round(sum(any(a + timedelta(days=i) in wet for i in range(days + 1)) for a in start) / len(start), 3)


def main():
    rows = clean(download())
    years = [[r for r in rows if a <= r["datetimeinit"][:7] < b] for a, b in YEARS]
    pts = [[r["xy"] for r in y if r["xy"]] for y in years]
    res = {"source": URL, "downloaded": datetime.now().isoformat(timespec="seconds"),
           "years": [{"from": a, "to_before": b, "reports": len(y), "with_location": len(p)}
                     for (a, b), y, p in zip(YEARS, years, pts)], "coverage": []}
    for radius in (30, 50):
        spots = pick_spots(pts[1], 200, radius)
        for k in (10, 50, 100, 200):
            res["coverage"].append({"cameras": k, "view_radius_m": radius,
                                    "share_of_next_year_reports": round(share_seen(spots[:k], pts[2], radius), 4),
                                    "share_of_same_year_reports": round(share_seen(spots[:k], pts[1], radius), 4)})
    until = datetime.fromisoformat(YEARS[-1][1] + "-01")
    mattress = [r for r in years[2] if "mattress" in r["description"].lower()]
    wet = download_rain(YEARS[2][0] + "-01", (until + timedelta(days=15)).date().isoformat())
    res["kinds"] = collections.Counter(r["description"] for r in rows).most_common()
    res["mattress_rain"] = {"rain_source": RAIN_URL, "rain_mm_per_day": RAIN_MM, "reports": len(mattress),
                            "share_rained_on_within_days": {d: rained_on(mattress, wet, d) for d in (1, 3, 7, 14)}}
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def check():
    pts = [(0, 0)] * 3 + [(5, 0)] + [(1000, 0)] * 2 + [(9000, 0)]
    assert pick_spots(pts, 2, 30)[1] == (1000, 0)
    assert share_seen([(0, 0)], pts, 30) == 4 / 7
    rows = [{"datetimeinit": "2026-01-01T09:00:00"}, {"datetimeinit": "2026-01-09T09:00:00"}]
    assert rained_on(rows, {date(2026, 1, 4)}, 2) == 0 and rained_on(rows, {date(2026, 1, 4)}, 3) == .5


if __name__ == "__main__":
    check()
    main()
