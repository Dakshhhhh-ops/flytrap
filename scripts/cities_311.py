"""Does the problem FlyTrap works on show up outside Oakland? New York and San Francisco's public 311 reports.

    python scripts/cities_311.py            # downloads about 45 MB, writes docs/cities-311.json

Two questions: how often does a crew find nothing, and how often is a cleaned address reported again within 90 days?
A repeat only counts from the third day after closing, so a second call about the same pile is mostly left out.
Data: "311 Service Requests from 2020 to Present" (NYC Open Data) and "311 Cases" (DataSF, PDDL).
"""
import collections
import csv
import io
import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

START, END = "2025-12-01", "2026-12-01"  # [from, to)
NYC = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
SF = "https://data.sf.gov/resource/vw6y-z8j6.csv"
GAP, WINDOW = timedelta(days=2), timedelta(days=90)
NYC_CLEANED = ("cleaned the location", "removed the items", "collected the requested items")
OUT = Path(__file__).resolve().parents[1] / "docs" / "cities-311.json"


def download(url, select, where, order):
    q = {"$select": select, "$where": where, "$order": order, "$limit": "500000"}
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(q)}", timeout=300) as r:
        return list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))


def place(address, borough=""):
    """House number and street, or None: "3 AVENUE" is a whole street, not a spot."""
    street = " ".join(address.split(",")[0].upper().split())
    words = street.split()
    if len(words) < 3 or not words[0][0].isdigit():
        return None
    return f"{street}|{borough}"


def repeats(rows, end):
    """rows: (place, opened, closed or None, cleaned). Cleanups with 90 days of data after them, and those hit again."""
    opened, cleaned = collections.defaultdict(list), collections.defaultdict(dict)
    for p, o, c, ok in rows:
        if p:
            opened[p].append(o)
            if ok and c and c <= end - WINDOW:
                cleaned[p].setdefault(c.date(), c)  # several reports closed on one day are one cleanup
    hit = {p: [any(c + GAP < o <= c + WINDOW for o in opened[p]) for _, c in sorted(days.items())]
           for p, days in cleaned.items()}
    every, first = [h for v in hit.values() for h in v], [v[0] for v in hit.values()]
    return {"cleanups": len(every), "reported_again": sum(every), "share": round(sum(every) / len(every), 3),
            "addresses": len(first), "share_after_first_cleanup_at_each_address": round(sum(first) / len(first), 3)}


def when(text):
    return datetime.fromisoformat(text) if text else None


def part(n, of):
    return {"reports": n, "of": of, "share": round(n / of, 3)}


def new_york(end):
    rows = download(NYC, "unique_key,created_date,closed_date,resolution_description,incident_address,borough",
                    f"complaint_type='Illegal Dumping' and created_date>='{START}' and created_date<'{END}'",
                    "unique_key")
    nothing = sum("found no condition" in r["resolution_description"] for r in rows)
    return {"source": NYC, "found_no_condition": part(nothing, len(rows)),
            "repeat": repeats([(place(r["incident_address"], r["borough"]), when(r["created_date"]),
                                when(r["closed_date"]), any(t in r["resolution_description"] for t in NYC_CLEANED))
                               for r in rows], end)}


def san_francisco(end):
    rows = download(SF, "service_request_id,requested_datetime,closed_date,status_notes,source,address,"
                        "case(media_url is not null,1,true,0) as photo",
                    f"agency_responsible='Recology - Abandoned' and requested_datetime>='{START}' "
                    f"and requested_datetime<'{END}'", "service_request_id")
    for r in rows:
        r["note"] = r["status_notes"].lower().replace("_", " ")
    lost = lambda rs: part(sum("unable to locate" in r["note"] for r in rs), len(rs))
    online = [r for r in rows if r["source"] in ("Mobile", "Web")]  # phone reports cannot carry a photo
    return {"source": SF, "unable_to_locate": lost(rows),
            "unable_to_locate_with_photo": lost([r for r in online if r["photo"] == "1"]),
            "unable_to_locate_without_photo": lost([r for r in online if r["photo"] == "0"]),
            "repeat": repeats([(place(r["address"]), when(r["requested_datetime"]), when(r["closed_date"]),
                                "case resolved" in r["note"]) for r in rows], end)}


def main():
    end = datetime.fromisoformat(END)
    res = {"from": START, "to_before": END, "downloaded": datetime.now().isoformat(timespec="seconds"),
           "new_york": new_york(end), "san_francisco": san_francisco(end)}
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def check():
    assert place("3 AVENUE") is None and place("AVENUE OF X") is None
    assert place("1990 Sutter  St, Virtual, SF") == place("1990 SUTTER ST, SF 94115")
    d = lambda n: datetime(2026, 1, 1) + timedelta(days=n)
    rows = [("a", d(0), d(1), True), ("a", d(2), d(3), False),   # day 2: same pile, does not count
            ("b", d(0), d(1), True), ("b", d(40), None, False),  # counts
            ("c", d(0), d(1), True), ("c", d(95), None, False)]  # after 90 days
    assert repeats(rows, d(200))["reported_again"] == 1
    assert repeats(rows, d(200))["cleanups"] == 3


if __name__ == "__main__":
    check()
    main()
