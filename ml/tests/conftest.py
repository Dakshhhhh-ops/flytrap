import json

import cv2
import numpy as np
import pytest

FPS, SECONDS, W, H = 10, 12, 160, 120
ONSET = 5


def write_video(path, scene_seed, dump_at=None, walker=False):
    """Static textured scene; optionally a box appears at `dump_at` s and stays, or a box walks across."""
    bg = cv2.GaussianBlur(np.random.default_rng(scene_seed).integers(0, 255, (H, W, 3), np.uint8), (7, 7), 0)
    noise = np.random.default_rng(0)
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (W, H))
    for i in range(FPS * SECONDS):
        f = cv2.add(bg, noise.integers(0, 4, bg.shape, np.uint8))
        if dump_at is not None and i >= dump_at * FPS:
            cv2.rectangle(f, (60, 70), (95, 100), (20, 200, 240), -1)
        if walker:
            x = (i * 8) % W
            cv2.rectangle(f, (x, 30), (x + 12, 60), (255, 255, 255), -1)
        out.write(f)
    out.release()


@pytest.fixture(scope="session")
def mivia(tmp_path_factory):
    """MIVIA-style root: train/{videos,labels}; positives film scene 1, negatives scene 2 (a scene shortcut)."""
    root = tmp_path_factory.mktemp("mivia")
    (root / "train" / "videos").mkdir(parents=True)
    (root / "train" / "labels").mkdir()
    for k in range(8):
        vid, pos = f"syn{k:02d}", k % 2 == 0
        write_video(root / "train" / "videos" / f"{vid}.avi", 1 if pos else 2, ONSET if pos else None, walker=not pos)
        ann = {"label": "true" if pos else "false", "timestamp": ONSET if pos else -1,
               "metadata": {"video_id": f"{vid}.avi", "frame_rate": FPS, "duration": SECONDS,
                            "event_type": ("static dumping" if k % 4 == 0 else "dynamic dumping") if pos else "normal"}}
        (root / "train" / "labels" / f"{vid}.json").write_text(json.dumps(ann))
    return root
