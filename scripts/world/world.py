"""Merge raw/*.csv into one table and ask, in every country the same way: does a reported spot get reported again?

Same measure everywhere, because closing dates mean different things in different cities: a spot is a 50 m square, and
"again" is another report 8 to 90 days later. Days 1 to 7 are skipped so repeat calls about one pile do not count.
"""
import csv, glob, json, math, sys, collections, bisect
from datetime import date, datetime
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
CELL, SKIP, WINDOW = 50, 7, 90
COLS = ["country", "city", "source_id", "opened", "closed", "lat", "lon", "address", "category", "status"]


def load():
    out, drop = {}, collections.Counter()
    for p in sorted(glob.glob(str(HERE / "raw" / "*.csv"))):
        for r in csv.DictReader(open(p, encoding="utf-8")):
            k = r["country"], r["city"]
            g = out.setdefault(k, {})
            try:
                d = datetime.fromisoformat(r["opened"].replace("Z", "+00:00")).date()
                la, lo = float(r["lat"]), float(r["lon"])
                assert -90 < la < 90 and -180 < lo < 180 and (la or lo) and d <= date(2026, 12, 21)
            except (ValueError, AssertionError):
                drop[k] += 1
                continue
            if r["source_id"] in g:
                drop[k] += 1
                continue
            g[r["source_id"]] = (d, la, lo, None)
    return {k: list(v.values()) for k, v in out.items()}, drop


def samples(rows):
    """One row per spot and report day with 90 days of data on both sides: (count, recent, gap) and reported again."""
    spots = collections.defaultdict(set)
    for d, la, lo, _ in rows:
        y = la * 111_320
        x = lo * 111_320 * math.cos(math.radians(round(la, 1)))
        spots[int(x // CELL), int(y // CELL)].add(d.toordinal())
    days = sorted(d.toordinal() for d, *_ in rows)
    # trim stray early or late rows: the period holding the middle 99% of reports
    lo_, hi_ = days[len(days) // 200], days[-1 - len(days) // 200]
    X, y = [], []
    for s in spots.values():
        v = sorted(s)
        for i, t in enumerate(v):
            if not lo_ + WINDOW <= t <= hi_ - WINDOW:
                continue
            a = bisect.bisect_left(v, t - WINDOW)
            X.append((i - a + 1, sum(t - u <= 30 for u in v[a:i + 1]), t - v[i - 1] if i > a else 91))
            j = bisect.bisect_right(v, t + SKIP)
            y.append(j < len(v) and v[j] <= t + WINDOW)
    return np.array(X, float).reshape(-1, 3), np.array(y, bool), date.fromordinal(lo_), date.fromordinal(hi_)


def check():
    mk = lambda o: (date.fromordinal(740000 + o), 10.0, 20.0, {})
    X, y, *_ = samples([mk(0), mk(100), mk(103), mk(150), mk(400)])
    assert y.tolist() == [True, True, False] and X[:, 0].tolist() == [1, 2, 3]


def main():
    data, drop = load()
    S, res = {}, {"sources": [], "unseen_country": [], "rule": f"{CELL} m square, again = day {SKIP + 1} to {WINDOW}"}
    for k, rows in sorted(data.items()):
        if not rows:
            print("EMPTY", k, drop[k]); continue
        X, y, a, b = samples(rows)
        e = {"country": k[0], "city": k[1], "reports": len(rows), "dropped": drop[k], "from": str(a), "to": str(b),
             "spot_days": len(y)}
        if len(y):
            one, three = y[X[:, 0] == 1], y[X[:, 0] >= 3]
            e |= {"again": round(float(y.mean()), 3), "again_first_report": round(float(one.mean()), 3) if len(one) else None,
                  "spot_days_3plus": len(three), "again_3plus": round(float(three.mean()), 3) if len(three) >= 50 else None}
            e["again_by_report_days"] = {str(k): round(float(y[np.minimum(X[:, 0], 6) == k].mean()), 3)
                                         for k in range(1, 7) if (np.minimum(X[:, 0], 6) == k).sum() >= 50}  # 6 = 6 or more
        res["sources"].append(e); print(e)
        if len(y) >= 300 and 0 < y.mean() < 1 and y.sum() >= 30:
            S[k] = (X, y)
    for c in sorted({k[0] for k in S}):
        tr = [v for k, v in S.items() if k[0] != c]
        if not tr: continue
        X = np.log1p(np.vstack([v[0] for v in tr])); y = np.concatenate([v[1] for v in tr])
        w = np.concatenate([np.full(len(v[1]), 1 / len(v[1])) for v in tr]); w *= len(w) / w.sum()  # every city counts the same
        ms = LogisticRegression().fit(X, y, w), HistGradientBoostingClassifier(max_iter=80, max_depth=3, random_state=0).fit(X, y, w)
        for k, (Xt, yt) in S.items():
            if k[0] != c: continue
            e = {"country": c, "city": k[1], "n": len(yt), "count": round(roc_auc_score(yt, Xt[:, 0]), 3)}
            for n, m in zip(("logistic", "boosting"), ms):
                e[n] = round(roc_auc_score(yt, m.predict_proba(np.log1p(Xt))[:, 1]), 3)
            res["unseen_country"].append(e); print(e)
    ok = [e for e in res["sources"] if e["spot_days"] >= 300]
    res["median_by_report_days"] = {str(k): round(float(np.median([e["again_by_report_days"][str(k)] for e in ok
                                    if str(k) in e["again_by_report_days"]])), 3) for k in range(1, 7)}
    res["range_by_report_days"] = {str(k): [min(v), max(v)] for k in range(1, 7)
                                   for v in [[e["again_by_report_days"][str(k)] for e in ok if str(k) in e["again_by_report_days"]]]}
    print(res["median_by_report_days"], res["range_by_report_days"])
    (HERE / "world.json").write_text(json.dumps(res, indent=1))
    n, countries = 0, set()
    with open(HERE / "combined.csv", "w", newline="", encoding="utf-8") as f:  # every row with a date, location or not
        w = csv.DictWriter(f, COLS, extrasaction="ignore"); w.writeheader()
        for p in sorted(glob.glob(str(HERE / "raw" / "*.csv"))):
            for r in csv.DictReader(open(p, encoding="utf-8")):
                if r["opened"][:4].isdigit():
                    w.writerow(r); n += 1; countries.add(r["country"])
    res["combined"] = {"rows": n, "countries": sorted(countries)}
    (HERE / "world.json").write_text(json.dumps(res, indent=1))
    print("combined", n, sorted(countries))


if __name__ == "__main__":
    check()
    main()
