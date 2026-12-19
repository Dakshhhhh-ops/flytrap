"""Camera-disjoint K-fold: every camera's videos land in exactly one fold (protocol of watch-the-act-iwdd, MIT)."""
import random
from collections import defaultdict


def camera_folds(videos, k=5, seed=0) -> list[tuple[list[int], list[int]]]:
    """[(train_idx, eval_idx)] * k. Cameras are shuffled with `seed`, then the largest goes to the smallest fold."""
    by_cam = defaultdict(list)
    for i, v in enumerate(videos):
        by_cam[v.camera_id].append(i)
    if len(by_cam) < k:
        raise ValueError(f"{len(by_cam)} cameras cannot fill {k} camera-disjoint folds")
    cams = sorted(by_cam)
    random.Random(seed).shuffle(cams)
    cams.sort(key=lambda c: -len(by_cam[c]))  # stable sort keeps the seeded order among equal sizes
    folds = [[] for _ in range(k)]
    for c in cams:
        min(folds, key=len).extend(by_cam[c])
    out = []
    for f in folds:
        ev = set(f)
        tr = [i for i in range(len(videos)) if i not in ev]
        assert not {videos[i].camera_id for i in tr} & {videos[i].camera_id for i in f}, "camera overlap"
        out.append((tr, sorted(f)))
    return out
