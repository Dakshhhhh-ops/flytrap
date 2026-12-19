import pytest

from ml.data import Video
from ml.score import score
from ml.splits import camera_folds


def test_window_edges():
    gt = {"a": 10.0, "b": 10.0, "c": 10.0, "d": 10.0}
    s = score(gt, {"a": 7.0, "b": 20.0, "c": 6.9, "d": 20.1})
    # a, b inside [g-3, g+10]; c, d mistimed -> FP and FN each
    assert (s["tp"], s["fp"], s["fn"]) == (2, 2, 2)
    assert s["median_onset_error"] == 6.5


def test_negatives_and_misses():
    gt = {"pos": 5.0, "miss": 5.0, "neg": None, "neg2": None}
    s = score(gt, {"pos": 6.0, "neg": 1.0})
    assert (s["tp"], s["fp"], s["fn"], s["tn"]) == (1, 1, 1, 1)
    assert s["precision"] == s["recall"] == s["f1"] == 0.5
    assert s["median_onset_error"] == 1.0


def test_empty_and_unknown():
    s = score({"x": None}, {})
    assert s["f1"] == 0.0 and s["median_onset_error"] is None and s["tn"] == 1
    with pytest.raises(ValueError):
        score({"x": None}, {"y": 1.0})


def _videos():
    return [Video(f"v{i}.mp4", f"cam{i % 7}", i % 2, 3.0 if i % 2 else None, "static", 25.0, 250) for i in range(40)]


def test_camera_disjoint_deterministic():
    vids = _videos()
    folds = camera_folds(vids, 5, seed=3)
    assert folds == camera_folds(vids, 5, seed=3)
    assert sorted(i for _, ev in folds for i in ev) == list(range(40))
    for tr, ev in folds:
        assert not {vids[i].camera_id for i in tr} & {vids[i].camera_id for i in ev}
    with pytest.raises(ValueError):
        camera_folds(vids, 8)
