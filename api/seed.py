"""Seed demo events: python -m api.seed (from the repo root). Uses demo/*.mp4, or makes synthetic clips."""
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402

from api.main import CAMERAS, ROOT, app  # noqa: E402


def synthetic_clip(out: Path, seed: int) -> None:
    """A few seconds of a grey 'street' where a brown box (the dump) appears halfway."""
    raw = out.with_suffix(".raw.mp4")
    w = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    rng = np.random.default_rng(seed)
    for i in range(60):
        f = np.full((240, 320, 3), 90, np.uint8) + rng.integers(0, 12, (240, 320, 3), dtype=np.uint8)
        if i >= 30:
            cv2.rectangle(f, (140, 150), (200, 200), (40, 70, 120), -1)
        w.write(f)
    w.release()
    # browsers need H.264
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(out)], check=True)
    raw.unlink()


def still_of(clip: Path) -> bytes:
    cap = cv2.VideoCapture(str(clip))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, cap.get(cv2.CAP_PROP_FRAME_COUNT) - 1))
    ok, frame = cap.read()
    cap.release()
    assert ok, f"cannot read {clip}"
    return cv2.imencode(".jpg", frame)[1].tobytes()


def main() -> None:
    clips = sorted((ROOT / "demo").glob("*.mp4"))
    tmp = Path(tempfile.mkdtemp())
    if not clips:
        clips = [tmp / f"synthetic{i}.mp4" for i in range(3)]
        for i, c in enumerate(clips):
            synthetic_clip(c, i)
    client, cams = TestClient(app), list(CAMERAS)
    for i, clip in enumerate(clips):
        onset = datetime.now(timezone.utc) - timedelta(hours=3 * i + 1)
        meta = {"camera_id": cams[i % len(cams)], "onset_ts": onset.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "onset_sec": 10.0, "dump_type": ["static", "dynamic"][i % 2], "confidence": round(0.9 - 0.1 * i, 2),
                "bbox": [140, 150, 60, 50], "size_estimate": ["small", "medium", "large"][i % 3],
                "source": "file", "model": "flytrap-v1"}
        r = client.post("/api/events", data={"meta": json.dumps(meta)},
                        files={"clip": ("c.mp4", clip.read_bytes(), "video/mp4"),
                               "still": ("s.jpg", still_of(clip), "image/jpeg")})
        r.raise_for_status()
        print("seeded", r.json()["id"], "from", clip.name)


if __name__ == "__main__":
    main()
