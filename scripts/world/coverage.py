"""Camera-coverage replay: if cameras had watched the most-reported spots, how much of the next 90 days would they see?

At a cut-off date every 30 days, spots (50 m squares, as in world.py) are ranked by their reports in the 180 days
before. We then count how many of the next 90 days' reports fall on the top 1% of spots and on the top 50 spots, and
compare that with the same number of spots picked at random from those with a past report.
    python scripts/world/coverage.py C:/dev/flytrap-data/raw   (writes docs/coverage.json)
"""
import collections, json, math, statistics, sys
from datetime import date
from pathlib import Path
import csv, re
from scipy.stats import spearmanr
import world

PAST, NEXT, STEP = 180, 90, 30


def cell(la, lo):
    return int(lo * 111_320 * math.cos(math.radians(round(la, 1))) // world.CELL), int(la * 111_320 // world.CELL)


def replay(rows):
    """rows: (ordinal day, cell). One dict per cut-off date."""
    if not rows:
        return []
    days = sorted(d for d, _ in rows)
    lo_, hi_ = days[len(days) // 200], days[-1 - len(days) // 200]
    out = []
    for t in range(lo_ + PAST, hi_ - NEXT + 1, STEP):
        past, nxt = collections.Counter(), collections.Counter()
        for d, c in rows:
            if t - PAST <= d < t:
                past[c] += 1
            elif t <= d < t + NEXT:
                nxt[c] += 1
        total = sum(nxt.values())
        if not past or total < 100:
            continue
        ranked = [c for c, _ in past.most_common()]
        k1 = max(1, math.ceil(len(ranked) / 100))
        in_past = sum(nxt[c] for c in past)
        seen = lambda k: sum(nxt[c] for c in ranked[:k]) / total
        out.append({"cutoff": date.fromordinal(t).isoformat(), "spots_with_past": len(ranked), "top1pct_spots": k1,
                    "next_reports": total, "top1pct": seen(k1), "random1pct": in_past * k1 / len(ranked) / total,
                    "top50": seen(50), "random50": in_past * min(50, len(ranked)) / len(ranked) / total,
                    "any_past": in_past / total})
    return out


def summarise(cuts):
    med = lambda k: round(statistics.median(c[k] for c in cuts), 3)
    return {"cutoffs": len(cuts), "first": cuts[0]["cutoff"], "last": cuts[-1]["cutoff"],
            "spots_with_past": int(statistics.median(c["spots_with_past"] for c in cuts)),
            "top1pct_spots": int(statistics.median(c["top1pct_spots"] for c in cuts)),
            **{k: med(k) for k in ("top1pct", "random1pct", "top50", "random50", "any_past")}}


def wards(rows, top=0.10):
    """Ward-level version for places with no coordinates. rows: (ordinal day, ward)."""
    names = sorted({w for _, w in rows})
    days = sorted(d for d, _ in rows)
    lo_, hi_ = days[len(days) // 200], days[-1 - len(days) // 200]
    k, out = max(1, round(len(names) * top)), []
    for t in range(lo_ + PAST, hi_ - NEXT + 1, STEP):
        past, nxt = collections.Counter(), collections.Counter()
        for d, w in rows:
            if t - PAST <= d < t:
                past[w] += 1
            elif t <= d < t + NEXT:
                nxt[w] += 1
        total = sum(nxt.values())
        if not past or total < 100:
            continue
        ranked = sorted(names, key=lambda w: -past[w])
        out.append({"cutoff": date.fromordinal(t).isoformat(), "top10pct": sum(nxt[w] for w in ranked[:k]) / total,
                    "random10pct": k / len(names),
                    "spearman": float(spearmanr([past[w] for w in names], [nxt[w] for w in names])[0])})
    med = lambda key: round(statistics.median(c[key] for c in out), 3)
    return {"wards": len(names), "top_wards": k, "cutoffs": len(out), "first": out[0]["cutoff"], "last": out[-1]["cutoff"],
            **{key: med(key) for key in ("top10pct", "random10pct", "spearman")}}


def check():
    rows = [(d, (0, 0)) for d in range(0, 400, 2)] + [(d, (i, 1)) for i in range(1, 100) for d in (i, 200 + i, 300 + i)]
    r = replay(rows)
    assert r and all(c["top1pct_spots"] == 1 and c["top1pct"] > c["random1pct"] for c in r), r[:1]


check()
if __name__ == "__main__":
    world.HERE = Path(sys.argv[1]).parent
    data, _ = world.load()
    res = {}
    for (country, city), rows in sorted(data.items(), key=lambda kv: kv[0][1]):
        cuts = replay([(d.toordinal(), cell(la, lo)) for d, la, lo, _ in rows])
        if cuts:
            res[city] = {"country": country, **summarise(cuts)}
            print(city, res[city])
        else:
            print(city, "too little data")
    bl = [(date.fromisoformat(r["opened"][:10]).toordinal(), re.search(r"Ward: ([^,]+)", r["address"]).group(1))
          for r in csv.DictReader(open(Path(sys.argv[1]) / "in_bengaluru.csv", encoding="utf-8"))]
    res_wards = {"Bengaluru": {"country": "IN", **wards(bl)}}
    print(res_wards)
    out = Path(__file__).resolve().parents[2] / "docs" / "coverage.json"
    out.write_text(json.dumps({"past_days": PAST, "next_days": NEXT, "step_days": STEP, "cell_m": world.CELL,
                               "cities": res, "ward_level": res_wards}, indent=1))
