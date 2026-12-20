"""After a cleanup, how likely is the spot to be reported again? Does a trained model beat counting past reports?

    python scripts/refill_risk.py           # downloads about 80 MB, writes docs/refill-risk.json

Trained on cleanups from March to August 2025, tested on December 2025 to August 2026, and across cities: a model
trained in San Francisco is tested in New York and the other way round. Data and cleanup rules: cities_311.py.
"""
import bisect
import collections
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

import cities_311 as c

START, END = "2024-12-01", "2026-12-01"
TRAIN = date(2025, 3, 1), date(2025, 9, 1)
TEST = date(2025, 12, 1), date(2026, 9, 1)  # leaves 90 days of reports after the last cleanup
OUT = Path(__file__).resolve().parents[1] / "docs" / "refill-risk.json"


def cleanups(rows):
    """rows: (place, opened, closed or None, cleaned) -> (day, features, reported again within 90 days).
    Features use only what was known at the cleanup: days with a report in the last 90 and 30 days (the cleaned pile
    included), and days since the report day before this one (91 = none)."""
    opened, closed = collections.defaultdict(list), collections.defaultdict(dict)
    for p, o, cl, ok in rows:
        if p:
            opened[p].append(o)
            if ok and cl:
                closed[p].setdefault(cl.date(), cl)
    out = []
    for p, days in closed.items():
        for day, t in days.items():
            if not (TRAIN[0] <= day < TRAIN[1] or TEST[0] <= day < TEST[1]):
                continue
            known = sorted({o.date() for o in opened[p] if t - c.WINDOW <= o <= t})
            recent = sum((day - d).days <= 30 for d in known)
            gap = (day - known[-2]).days if len(known) > 1 else 91
            out.append((day, (len(known), recent, gap), any(t + c.GAP < o <= t + c.WINDOW for o in opened[p])))
    return out


def load():
    when = f">='{START}'", f"<'{END}'"
    ny = c.download(c.NYC, "unique_key,created_date,closed_date,resolution_description,incident_address,borough",
                    f"complaint_type='Illegal Dumping' and created_date{when[0]} and created_date{when[1]}", "unique_key")
    sf = c.download(c.SF, "service_request_id,requested_datetime,closed_date,status_notes,address",
                    f"agency_responsible='Recology - Abandoned' and requested_datetime{when[0]} "
                    f"and requested_datetime{when[1]}", "service_request_id")
    return {"new_york": cleanups([(c.place(r["incident_address"], r["borough"]), c.when(r["created_date"]),
                                   c.when(r["closed_date"]), any(t in r["resolution_description"] for t in c.NYC_CLEANED))
                                  for r in ny]),
            "san_francisco": cleanups([(c.place(r["address"]), c.when(r["requested_datetime"]), c.when(r["closed_date"]),
                                        "case resolved" in r["status_notes"].lower().replace("_", " ")) for r in sf])}


def xy(rows):
    return np.array([[math.log1p(v) for v in f] for _, f, _ in rows]), np.array([y for *_, y in rows])


def main():
    data = load()
    part = lambda city, span: [r for r in data[city] if span[0] <= r[0] < span[1]]
    res = {"train_cleanups": {k: len(part(k, TRAIN)) for k in data}, "by_days_with_a_report": {}, "auc": []}
    for city in data:
        test = part(city, TEST)
        seen = [(min(f[0], 6), y) for _, f, y in test]
        res["by_days_with_a_report"][city] = {
            str(k): {"cleanups": sum(n == k for n, _ in seen), "reported_again": round(np.mean([y for n, y in seen if n == k]), 3)}
            for k in range(1, 7)}  # 6 means 6 or more
        x, y = xy(test)
        res["auc"].append({"tested_in": city, "method": "count past report days", "auc": round(roc_auc_score(y, x[:, 0]), 3)})
        for source in data:
            for name, model in (("logistic regression", LogisticRegression()),
                                ("gradient boosting", HistGradientBoostingClassifier(max_iter=80, max_depth=3, random_state=0))):
                p = model.fit(*xy(part(source, TRAIN))).predict_proba(x)[:, 1]
                res["auc"].append({"tested_in": city, "method": name, "trained_in": source, "auc": round(roc_auc_score(y, p), 3)})
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


def check():
    d = lambda n: datetime(2026, 1, 1, 12) + timedelta(days=n)
    got = cleanups([("a", d(0), d(1), True), ("a", d(20), d(21), True), ("a", d(200), None, False)])
    assert [(f, y) for _, f, y in got] == [((1, 1, 91), True), ((2, 2, 21), False)]


if __name__ == "__main__":
    check()
    main()
