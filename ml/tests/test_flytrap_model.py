"""Synthetic check of the act features and the FlyTrap fit/predict loop (no YOLO, no dataset)."""
from dataclasses import dataclass

import cv2
import numpy as np
import pytest

from ml import ft_features
from ml.flytrap_model import FlyTrapPredictor, load_flytrap, window_features


@dataclass
class V:
    path: str
    camera_id: str
    label: int
    onset_sec: float | None
    dump_type: str = "static"


def make_video(path, drop_at, bg=(90, 90, 90), secs=40, fps=10):
    """A block walks across the frame; if drop_at is set it leaves a box there that stays."""
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (320, 240))
    rng = np.random.default_rng(len(str(path)))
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
    assert window_features(f["x"]).shape == (len(f["x"]), 6 * len(ft_features.CHANNELS))


def test_fit_predict_finds_onset(tmp_path):
    vids = []
    for i in range(12):
        bg = (60 + 15 * (i % 6),) * 3
        drop = 8 + 2 * (i % 5) if i % 2 == 0 else None
        p = tmp_path / f"v{i}.avi"
        make_video(p, drop, bg=bg)
        vids.append(V(str(p), f"cam{i % 6}", int(drop is not None), drop))
    m = FlyTrapPredictor(use_yolo=False)
    m.fit(vids)
    pos_out = m.predict(vids[0].path)
    assert pos_out and -3 <= pos_out[0]["onset_sec"] - vids[0].onset_sec <= 10
    assert set(pos_out[0]) == {"onset_sec", "confidence", "bbox", "dump_type"}
    w = tmp_path / "w.pkl"
    m.save(str(w))
    m2 = load_flytrap(str(w))
    m2.use_yolo = False
    assert m2.predict(vids[0].path) == pos_out
    assert m.predict(vids[1].path) == []
