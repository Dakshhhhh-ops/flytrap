import cv2
import numpy as np

from scripts.check_data import check_split


def test_check_split(tmp_path):
    (tmp_path / "videos").mkdir()
    (tmp_path / "labels").mkdir()
    vw = cv2.VideoWriter(str(tmp_path / "videos" / "vid0001.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (32, 32))
    for _ in range(20):
        vw.write(np.zeros((32, 32, 3), np.uint8))
    vw.release()
    good = (tmp_path / "videos" / "vid0001.mp4").read_bytes()
    (tmp_path / "videos" / "vid0003.mp4").write_bytes(good[: len(good) // 3])  # truncated download
    (tmp_path / "labels" / "vid0001.json").write_text("{}")
    (tmp_path / "labels" / "vid0009.json").write_text("{}")
    r = check_split(tmp_path, 4)
    assert r["videos"] == 2 and r["missing_ids"] == ["vid0002"]
    assert r["videos_without_labels"] == ["vid0003"] and r["labels_without_videos"] == ["vid0009"]
    assert list(r["unreadable"]) == ["vid0003"]
