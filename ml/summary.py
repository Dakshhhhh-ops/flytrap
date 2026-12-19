"""Mean and range over the splits of every predictor:  python -m ml.summary [results dir]
Uses each predictor's newest full run per seed. All README numbers come from this table."""
import json
import sys
from pathlib import Path

import numpy as np

from ml.score import score

NORMAL_HOURS = 1.52  # length of the 200 normal training videos


def rates(run, min_conf=0.0):
    """(F1, precision, recall, alarms on normal videos) with alarms below min_conf ignored."""
    p = run["cv_predictions"]
    keep = {k: v["alarm"]["onset_sec"] if v["alarm"] and v["alarm"]["confidence"] >= min_conf else None for k, v in p.items()}
    s = score({k: v["gt"] for k, v in p.items()}, keep)
    return s["f1"], s["precision"] or 0.0, s["recall"], sum(v["gt"] is None and keep[k] is not None for k, v in p.items())


if __name__ == "__main__":
    runs = {}
    for f in sorted(Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("results")).glob("*.json")):
        r = json.loads(f.read_text())
        if r["n_train"] == 399:
            runs[r["predictor"], r["protocol"].split("seed ")[1].split(";")[0]] = r
    print("| Predictor | splits | F1 mean (range) | Precision | Recall | False alarms /200 | per hour | Onset error s |\n|---|---|---|---|---|---|---|---|")
    for name in sorted({n for n, _ in runs}):
        rs = [r for (n, _), r in sorted(runs.items()) if n == name]
        for conf in (0.0, 0.6, 0.7, 0.8) if name == "flytrap" else (0.0,):
            x = np.array([rates(r, conf) for r in rs]); m = x.mean(0)
            err = np.mean([r["cv"]["median_onset_error"] for r in rs])
            print(f"| {name}{f' --min-confidence {conf}' if conf else ''} | {len(rs)} | {m[0]:.3f} ({x[:, 0].min():.3f} to {x[:, 0].max():.3f}) "
                  f"| {m[1]:.3f} | {m[2]:.3f} | {m[3]:.0f} | {m[3] / NORMAL_HOURS:.0f} | {err:.1f} |")
        for r in rs:
            if r["test"]:
                t = r["test"]; print(f"|   {name}, test split | | {t['f1']:.3f} | {t['precision']:.3f} | {t['recall']:.3f} | | | {t['median_onset_error']} |")
