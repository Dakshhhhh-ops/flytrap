"""Seed demo events: python -m api.seed [--if-empty] [--export DIR] (from the repo root).

Loads pre-processed events from demo/events/<name>/{meta.json,clip.mp4,still.jpg} (the worker's outbox
format, so clips are already blurred and only real detections become events), else makes synthetic clips.
Raw demo/*.mp4 is never posted: it is unblurred and may hold no dump at all.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402

from api.main import CAMERAS, ROOT, app, query  # noqa: E402

EVENTS = ROOT / "demo" / "events"


def synthetic_clip(out: Path, seed: int) -> None:
    """A few seconds of a grey 'street' where a brown box (the dump) appears halfway."""
    import cv2  # only the synthetic path needs opencv + ffmpeg; the deploy image ships pre-made events
    import numpy as np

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
    import cv2

    cap = cv2.VideoCapture(str(clip))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, cap.get(cv2.CAP_PROP_FRAME_COUNT) - 1))
    ok, frame = cap.read()
    cap.release()
    assert ok, f"cannot read {clip}"
    return cv2.imencode(".jpg", frame)[1].tobytes()


def make_synthetic(dest: Path, n: int = 3) -> None:
    """Write n synthetic events to dest/<name>/ in the outbox format."""
    cams = list(CAMERAS)
    for i in range(n):
        d = dest / f"synthetic{i}"
        d.mkdir(parents=True, exist_ok=True)
        synthetic_clip(d / "clip.mp4", i)
        (d / "still.jpg").write_bytes(still_of(d / "clip.mp4"))
        meta = {"camera_id": cams[i % len(cams)], "onset_ts": "2026-01-01T00:00:00Z", "onset_sec": 3.0,
                "dump_type": ["static", "dynamic"][i % 2], "confidence": round(0.9 - 0.1 * i, 2),
                "bbox": [140, 150, 60, 50], "size_estimate": ["small", "medium", "large"][i % 3],
                "source": "file", "model": "synthetic"}
        (d / "meta.json").write_text(json.dumps(meta))


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--if-empty", action="store_true", help="do nothing if the database already has events")
    p.add_argument("--export", type=Path, help="write synthetic events to this folder instead of seeding")
    args = p.parse_args(argv)
    if args.export:
        return make_synthetic(args.export)
    if args.if_empty and query("SELECT COUNT(*) AS n FROM events")[0]["n"]:
        return print("database already has events; not seeding")

    dirs = sorted(d for d in EVENTS.glob("*") if (d / "meta.json").is_file())
    tmp = None
    if not dirs:
        tmp = Path(tempfile.mkdtemp())
        make_synthetic(tmp)
        dirs = sorted(tmp.iterdir())
    client = TestClient(app)
    for i, d in enumerate(dirs):
        meta = json.loads((d / "meta.json").read_text())
        # restamp so the demo queue, ticket ages and stats look current
        meta["onset_ts"] = (datetime.now(timezone.utc) - timedelta(hours=3 * i + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        r = client.post("/api/events", data={"meta": json.dumps(meta)},
                        files={"clip": ("c.mp4", (d / "clip.mp4").read_bytes(), "video/mp4"),
                               "still": ("s.jpg", (d / "still.jpg").read_bytes(), "image/jpeg")})
        r.raise_for_status()
        print("seeded", r.json()["id"], "from", d.name)
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
