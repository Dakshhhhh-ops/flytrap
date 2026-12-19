import json

import cv2
import numpy as np
import pytest

from ml import bench
from ml.baselines import FirstFrameClassifier, FrameDiffBaseline, first_frame
from ml.data import load_split

from .conftest import FPS, ONSET, SECONDS


def test_load_split(mivia, tmp_path):
    vids = load_split(mivia, "train")
    assert len(vids) == 8 and sum(v.label for v in vids) == 4
    p = vids[0]
    assert p.onset_sec == ONSET and p.dump_type == "static" and p.camera_id == "solo-syn00"
    assert p.fps == pytest.approx(FPS) and p.n_frames == FPS * SECONDS
    assert vids[1].onset_sec is None and vids[1].dump_type == "normal"
    assert vids[2].dump_type == "dynamic"
    with pytest.raises(FileNotFoundError, match="test"):
        load_split(mivia, "test")
    with pytest.raises(FileNotFoundError, match="no JSON"):
        (tmp_path / "train").mkdir()
        load_split(tmp_path, "train")


def test_framediff(mivia):
    vids = load_split(mivia, "train")
    fd = FrameDiffBaseline()
    pos = fd.predict(vids[0].path)
    assert len(pos) == 1 and ONSET - 0.5 <= pos[0]["onset_sec"] <= ONSET + 0.5
    x, y, w, h = pos[0]["bbox"]
    assert abs(x - 60) < 8 and abs(y - 70) < 8
    assert fd.predict(vids[1].path) == []  # static scene with a passer-by


def test_firstframe_learns_scene(mivia):
    vids = load_split(mivia, "train")
    pixels = lambda p: cv2.resize(first_frame(p), (8, 8)).astype(np.float32).ravel()
    ff = FirstFrameClassifier(embed=pixels)
    ff.fit(vids[2:])
    assert ff.offset == pytest.approx(ONSET - SECONDS / 2)
    assert ff.predict(vids[1].path) == []
    (a,) = ff.predict(vids[0].path)
    assert a["onset_sec"] == pytest.approx(ONSET, abs=0.2)


def test_bench_framediff(mivia, tmp_path):
    res = bench.main(["--predictor", "framediff", "--folds", "2", "--root", str(mivia), "--out", str(tmp_path)])
    assert res["cv"]["f1"] == 1.0 and res["speed"]["fps"] > 0
    saved = json.loads(next(tmp_path.glob("framediff-*.json")).read_text())
    assert saved["cv"] == res["cv"] and len(saved["cv_predictions"]) == 8
