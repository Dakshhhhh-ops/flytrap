"""What would cameras at Oakland's worst dumping spots see? An estimate from the city's public 311 reports.

    python scripts/oakland_311.py            # downloads about 10 MB, writes docs/oakland-311.json

Spots are chosen from one year of reports and scored on the following year, so they get no credit for hindsight.
Data: "Service requests received by the Oakland Call Center (OAK 311)", data.oaklandca.gov, public domain.
"""
import collections
import csv
import io
import json
import math
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

URL = "https://data.oaklandca.gov/resource/quth-gb8e.csv"
YEARS = [("2023-12", "2024-12"), ("2024-12", "2025-12"), ("2025-12", "2026-12")]  # [from, to)
OUT = Path(__file__).resolve().parents[1] / "docs" / "oakland-311.json"
M_LAT, M_LON = 111_000.0, 111_000.0 * math.cos(math.radians(37.8))  # metres per degree in Oakland


def download():
    q = {"$select": "requestid,datetimeinit,datetimeclosed,description,status,srx,sry",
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


def days_to_close(rows):
    d = sorted((datetime.fromisoformat(r["datetimeclosed"]) - datetime.fromisoformat(r["datetimeinit"])).total_seconds() / 86400
               for r in rows if r["status"] == "CLOSED" and r["datetimeclosed"])
    return {"closed": len(d), "median_days": round(d[len(d) // 2], 1), "p90_days": round(d[int(len(d) * .9)], 1)}


def main():
    rows = clean(download())
    years = [[r for r in rows if a <= r["datetimeinit"][:7] < b] for a, b in YEARS]
    pts = [[r["xy"] for r in y if r["xy"]] for y in years]
    res = {"source": URL, "downloaded": datetime.now().isoformat(timespec="seconds"),
           "years": [{"from": a, "to_before": b, "reports": len(y), "with_location": len(p), **days_to_close(y)}
                     for (a, b), y, p in zip(YEARS, years, pts)], "coverage": []}
    for radius in (30, 50):
        spots = pick_spots(pts[1], 200, radius)
        for k in (10, 50, 100, 200):
            res["coverage"].append({"cameras": k, "view_radius_m": radius,
                                    "share_of_next_year_reports": round(share_seen(spots[:k], pts[2], radius), 4),
                                    "share_of_same_year_reports": round(share_seen(spots[:k], pts[1], radius), 4)})
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def check():
    pts = [(0, 0)] * 3 + [(5, 0)] + [(1000, 0)] * 2 + [(9000, 0)]
    assert pick_spots(pts, 2, 30)[1] == (1000, 0)
    assert share_seen([(0, 0)], pts, 30) == 4 / 7


if __name__ == "__main__":
    check()
    main()
