"""Synthetic check of the pile features and the FlyTrap fit/predict loop (no YOLO, no V-JEPA, no dataset)."""
from dataclasses import dataclass

import cv2
import numpy as np
import pytest

from ml import action_features, ft_features
from ml.flytrap_model import DUMP_CLASSES, FlyTrapPredictor, _evidence, load_flytrap


@dataclass
class V:
    path: str
    camera_id: str
    label: int
    onset_sec: float | None
    dump_type: str = "static"
    fps: float = 10
    n_frames: int = 400


def make_video(path, drop_at, bg=(90, 90, 90), secs=40, fps=10):
    """A block walks across the frame; if drop_at is set it leaves a box there that stays."""
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (320, 240))
    rng = np.random.default_rng(0)
    base = np.full((240, 320, 3), bg, np.uint8)
    for i in range(secs * fps):
        t = i / fps
        f = base.copy()
        cx = int(-30 + (t % 10) * 40)  # walker enters from off-frame every 10 s (no ghost in the first frame)
        cv2.rectangle(f, (cx, 80), (cx + 20, 160), (30, 200, 30), -1)
        if drop_at is not None and t >= drop_at:
            cv2.rectangle(f, (150, 170), (190, 200), (20, 20, 220), -1)
        f = cv2.add(f, rng.integers(0, 6, f.shape, dtype=np.uint8))
        w.write(f)
    w.release()


@pytest.fixture(autouse=True)
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(ft_features, "CACHE_DIR", str(tmp_path / "cache"))


def test_static_blob_appears_after_drop(tmp_path):
    p = tmp_path / "pos.avi"
    make_video(p, drop_at=10)
    f = ft_features.extract(str(p), use_yolo=False)
    static = f["x"][:, ft_features.CHANNELS.index("static")]
    assert static[3:9].max() < 0.002 < static[13:25].mean()
    x, y, w, h = f["bbox"][20]
    assert 130 < x + w / 2 < 210 and 160 < y + h / 2 < 210
    assert ft_features.extract(str(p), use_yolo=False)["x"].shape == f["x"].shape  # cache hit


def fake_actions(drop, seed, n=40):
    """(n, 5, 174) action scores: noise, plus a "putting down" response in one tile of the clips that show the drop."""
    a = np.random.default_rng(seed).normal(0, 1, (n, 5, 174)).astype(np.float32)
    if drop is not None:
        a[drop - 2:drop + 1, 1 + seed % 4, DUMP_CLASSES] += 6
    return a


def test_fit_predict_finds_onset(tmp_path, monkeypatch):
    vids, acts = [], {}
    for i in range(12):
        drop = 8 + 2 * (i % 5) if i % 2 == 0 else None
        p = tmp_path / f"v{i}.avi"
        make_video(p, drop)
        acts[str(p)] = fake_actions(drop, i)
        vids.append(V(str(p), f"cam{i % 6}", int(drop is not None), drop, "static" if i % 4 else "dynamic"))
    monkeypatch.setattr(action_features, "extract", lambda path, cache=True: acts[str(path)])
    m = FlyTrapPredictor(use_yolo=False)
    m.fit(vids)
    out = m.predict(vids[0].path)
    assert out and -3 <= out[0]["onset_sec"] - vids[0].onset_sec <= 10
    assert set(out[0]) == {"onset_sec", "confidence", "bbox", "dump_type"} and 0.5 < out[0]["confidence"] <= 1
    assert out[0]["bbox"] and out[0]["dump_type"] in ("static", "dynamic")
    assert m.predict(vids[1].path) == []
    w = tmp_path / "w.npz"
    m.save(str(w))
    m2 = load_flytrap(str(w))
    m2.use_yolo = False
    assert m2.cache is False and m2.predict(vids[0].path) == out


def test_evidence_shows_what_stays_behind_and_who_is_around():
    act, when = (np.eye(174)[DUMP_CLASSES[0]], 0.0), (np.zeros(3 * 2 * 174), 0.0)
    a, x = np.zeros((30, 5, 174), np.float32), np.zeros((33, len(ft_features.CHANNELS)))
    a[11:14, 0, DUMP_CLASSES[0]] = 5
    nothing = _evidence(a, x, 13.0, act, when)
    x[15:, ft_features.CHANNELS.index("static")] = 0.01  # something new stays from second 15
    x[:, ft_features.CHANNELS.index("n_person")] = 4
    left = _evidence(a, x, 13.0, act, when)
    assert nothing.shape == left.shape == (15,) and nothing[0] == left[0] == 5
    assert (nothing[11], nothing[13]) == (0, 0) and 0 < left[11] <= 0.01 and left[13] == 2
