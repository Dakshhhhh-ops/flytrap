"""IWDD contest scoring. Logic follows iwdd/metric.py of watch-the-act-iwdd
(https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence, Angad Bajwa).

Positive video with onset g, prediction p (seconds): TP iff g-3 <= p <= g+10.
A mistimed alarm on a positive counts as FP and FN (the positive was not found); any alarm on a negative is FP;
a positive without alarm is FN.
"""
import statistics

CONTEST_WINDOW = (3.0, 10.0)


def score(gt: dict, pred: dict, window=CONTEST_WINDOW) -> dict:
    """gt: video_id -> onset s or None (negative). pred: video_id -> alarm s or None. Missing pred = no alarm."""
    extra = set(pred) - set(gt)
    if extra:
        raise ValueError(f"predictions for unknown videos, e.g. {sorted(extra)[:3]}")
    early, late = window
    tp = fp = fn = tn = 0
    errors = []
    for vid, g in gt.items():
        p = pred.get(vid)
        if g is None:
            fp, tn = fp + (p is not None), tn + (p is None)
        elif p is None:
            fn += 1
        elif g - early <= p <= g + late:
            tp += 1
            errors.append(abs(p - g))
        else:
            fp, fn = fp + 1, fn + 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"n": len(gt), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall, "f1": f1,
            "median_onset_error": statistics.median(errors) if errors else None}
