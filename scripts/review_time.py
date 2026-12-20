"""Seconds a reviewer spends per alarm, from the review times the console already stores.

Seed a fresh database with 20 alarms, review them all in the console in one sitting, then run:
    python scripts/review_time.py --db review-test.db [--alarms-per-day N]
The time per alarm is the gap between one decision and the next, so 20 reviews give 19 gaps.
"""
import argparse
import sqlite3
import statistics
from datetime import datetime


def gaps(times: list[str]) -> list[float]:
    t = sorted(datetime.fromisoformat(x.replace("Z", "+00:00")) for x in times)
    return [(b - a).total_seconds() for a, b in zip(t, t[1:])]


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", required=True)
    p.add_argument("--alarms-per-day", type=float, help="alarms one camera raises a day, e.g. from the live street test")
    a = p.parse_args(argv)
    con = sqlite3.connect(a.db)
    times = [r[0] for r in con.execute("SELECT reviewed_at FROM events WHERE reviewed_at IS NOT NULL")]
    g = gaps(times)
    if len(g) < 5:
        raise SystemExit(f"only {len(times)} reviewed alarms; review at least 6 in one sitting")
    med = statistics.median(g)
    print(f"{len(times)} alarms reviewed. Seconds per alarm: median {med:.1f}, mean {statistics.mean(g):.1f}, "
          f"slowest {max(g):.1f}")
    if a.alarms_per_day:
        print(f"At {a.alarms_per_day:g} alarms a day that is about {a.alarms_per_day * med / 60:.1f} reviewer minutes "
              f"per camera per day")


def check() -> None:
    assert gaps(["2026-12-21T05:00:10Z", "2026-12-21T05:00:00Z", "2026-12-21T05:00:16+00:00"]) == [10.0, 6.0]


check()
if __name__ == "__main__":
    main()
