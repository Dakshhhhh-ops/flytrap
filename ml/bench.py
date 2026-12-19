"""Camera-disjoint benchmark.

python -m ml.bench --predictor fixedtime|firstframe|framediff|flytrap --folds 5 [--eval-test] [--root DIR] [--limit N]
Writes ml/results/<predictor>-<timestamp>.json. Every README number must come from one of these files.
"""
import argparse
import datetime
import json
import sys
import tempfile
import time
from pathlib import Path

import psutil

from ml.data import load_split
from ml.score import score
from ml.splits import camera_folds

RESULTS = Path(__file__).with_name("results")
SPEED_VIDEOS = 5


def make(name):
    if name == "firstframe":
        from ml.baselines import FirstFrameClassifier
        return FirstFrameClassifier()
    if name == "fixedtime":
        from ml.baselines import FixedTimeBaseline
        return FixedTimeBaseline()
    if name == "framediff":
        from ml.baselines import FrameDiffBaseline
        return FrameDiffBaseline()
    try:
        from ml.flytrap_model import load_flytrap
    except ImportError as e:
        sys.exit(f"flytrap predictor unavailable: ml/flytrap_model.py with load_flytrap() could not be imported ({e})")
    return load_flytrap(None)  # untrained: bench fits it on the training folds only


def first_alarm(pred, path):
    alarms = pred.predict(path)
    return alarms[0] if alarms else None


def run(name, train, evalv):
    pred = make(name)
    pred.fit(train)
    alarms = {v.id: first_alarm(pred, v.path) for v in evalv}
    gt = {v.id: (v.onset_sec if v.label else None) for v in evalv}
    s = score(gt, {k: a and a["onset_sec"] for k, a in alarms.items()})
    return pred, s, alarms


def measure_speed(pred, videos):
    """fps = video frames processed per wall-clock second of predict(), with feature caches cleared."""
    import ml.baselines as b
    b.resnet_embedding.cache_clear()
    caches = [(m, m.CACHE_DIR) for n in ("ml.ft_features", "ml.action_features") if (m := sys.modules.get(n))]
    frames, sec = 0, 0.0
    with tempfile.TemporaryDirectory(prefix="flytrap-speed-") as tmp:
        try:
            for m, _ in caches:
                m.CACHE_DIR = tmp
            for v in videos:
                t = time.perf_counter()
                pred.predict(v.path)
                sec += time.perf_counter() - t
                frames += v.n_frames
        finally:
            for m, old in caches:
                m.CACHE_DIR = old  # else the test run would extract every training video again
    return {"fps": frames / sec if sec else None, "sec_per_video": sec / len(videos), "n_videos": len(videos)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictor", required=True, choices=["fixedtime", "firstframe", "framediff", "flytrap"])
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--eval-test", action="store_true", help="also fit on all of train and score the test split")
    ap.add_argument("--root", default=None, help="dataset root (default: MIVIA_ROOT or C:/data/mivia-iwdd)")
    ap.add_argument("--limit", type=int, default=0, help="use only the first N training videos (smoke runs)")
    ap.add_argument("--out", default=str(RESULTS))
    a = ap.parse_args(argv)

    torch = None
    if a.predictor != "framediff":
        import torch
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()

    train = load_split(a.root, "train")
    if a.limit:
        train = train[:a.limit]
    all_alarms, per_fold, gt = {}, [], {}
    for k, (tr, ev) in enumerate(camera_folds(train, a.folds, a.seed)):
        pred, s, alarms = run(a.predictor, [train[i] for i in tr], [train[i] for i in ev])
        per_fold.append(s)
        all_alarms.update(alarms)
        print(f"fold {k}: n={len(ev)} F1={s['f1']:.3f}", flush=True)
    gt = {v.id: (v.onset_sec if v.label else None) for v in train}
    pooled = score(gt, {k: a_ and a_["onset_sec"] for k, a_ in all_alarms.items()})
    speed = measure_speed(pred, [train[i] for i in ev][:SPEED_VIDEOS])

    test = None
    if a.eval_test:
        testv = load_split(a.root, "test")
        _, test, test_alarms = run(a.predictor, train, testv)

    mem = psutil.Process().memory_info()
    res = {
        "predictor": a.predictor, "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "protocol": f"camera-disjoint {a.folds}-fold CV on train, seed {a.seed}; window [g-3, g+10]",
        "n_train": len(train), "n_cameras": len({v.camera_id for v in train}),
        "cv": pooled, "cv_folds": per_fold, "test": test, "speed": speed,
        "peak_rss_mb": getattr(mem, "peak_wset", mem.rss) / 2**20,
        "peak_cuda_mb": torch.cuda.max_memory_allocated() / 2**20 if torch and torch.cuda.is_available() else None,
        "cv_predictions": {v.id: {"camera_id": v.camera_id, "gt": gt[v.id], "alarm": all_alarms[v.id]} for v in train},
        "test_predictions": test_alarms if a.eval_test else None,
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{a.predictor}-{datetime.datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(res, indent=1))

    fmt = lambda x: "-" if x is None else f"{x:.3f}"
    print(f"\n{'split':<10}{'n':>5}{'P':>8}{'R':>8}{'F1':>8}{'med err s':>11}")
    rows = [("cv", pooled)] + [(f" fold {k}", s) for k, s in enumerate(per_fold)] + ([("test", test)] if test else [])
    for name, s in rows:
        print(f"{name:<10}{s['n']:>5}{fmt(s['precision']):>8}{fmt(s['recall']):>8}{fmt(s['f1']):>8}{fmt(s['median_onset_error']):>11}")
    print(f"\nfps {fmt(speed['fps'])}  peak RSS {res['peak_rss_mb']:.0f} MB  "
          f"peak CUDA {fmt(res['peak_cuda_mb'])} MB\nwrote {path}")
    return res


if __name__ == "__main__":
    main()
