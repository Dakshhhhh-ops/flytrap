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
    """A drawn street: a blurred figure carries waste in, leaves it by the wall and walks off. Labelled as drawn."""
    import cv2  # only the synthetic path needs opencv + ffmpeg; the deploy image ships pre-made events
    import numpy as np

    W, H, FPS, SEC, DROP = 640, 360, 10, 20, 10
    rng = np.random.default_rng(seed)
    wall, road = [((120, 140, 160), (95, 95, 95)), ((110, 120, 115), (70, 72, 78)), ((95, 120, 150), (105, 105, 100))][seed % 3]
    street = np.full((H, W, 3), road, np.uint8)
    street[:150] = wall
    for y in range(0, 150, 15):  # bricks
        cv2.line(street, (0, y), (W, y), [int(c * .85) for c in wall], 1)
        for x in range((y // 15 % 2) * 20, W, 40):
            cv2.line(street, (x, y), (x, y + 15), [int(c * .85) for c in wall], 1)
    street[150:215] = (165, 168, 170)  # pavement
    street[215:222] = (120, 122, 125)  # kerb
    for x in range(20, W, 120):
        cv2.rectangle(street, (x, 290), (x + 60, 296), (200, 205, 205), -1)
    street = np.clip(street + rng.normal(0, 5, street.shape), 0, 255).astype(np.uint8)
    spot = 250 + 70 * (seed % 3)
    bags = [(int(rng.integers(-24, 24) * (1 + seed % 3)), int(rng.integers(13, 20))) for _ in range(3 + 2 * (seed % 3))]

    def waste(img, x, y):
        if seed % 3 == 1:  # a mattress on its side against the wall
            cv2.rectangle(img, (x - 42, y - 48), (x + 42, y), (215, 222, 228), -1)
            cv2.rectangle(img, (x - 42, y - 48), (x + 42, y), (150, 160, 170), 3)
            for dx in range(-28, 29, 14):
                cv2.line(img, (x + dx, y - 44), (x + dx, y - 4), (190, 198, 206), 1)
            return
        cv2.rectangle(img, (x - 18, y - 30), (x + 16, y), (90, 135, 175), -1)
        cv2.line(img, (x - 1, y - 30), (x - 1, y), (70, 105, 140), 2)
        for dx, r in bags:
            cv2.ellipse(img, (x + dx, y - r + 4), (r, r), 0, 0, 360, (45, 42, 40), -1)
            cv2.circle(img, (x + dx, y - 2 * r + 4), 4, (60, 57, 55), -1)

    raw = out.with_suffix(".raw.mp4")
    w = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for i in range(SEC * FPS):
        t, f = i / FPS, street.copy()
        x = int(spot - 345 + 310 * min(1, t / DROP)) if t < DROP else int(spot - 35 - (t - DROP) * 60)
        if t >= DROP:
            waste(f, spot, 205)
        if x > -100:
            if t < DROP:
                waste(f, x + 35, 190)
            cv2.rectangle(f, (x - 12, 125), (x + 12, 200), (110, 70, 50), -1)
            cv2.circle(f, (x, 112), 12, (120, 150, 190), -1)
            x1, x2 = max(0, x - 34), min(W, x + 26)
            if x2 > x1:
                f[88:212, x1:x2] = cv2.GaussianBlur(f, (51, 51), 0)[88:212, x1:x2]
        f = cv2.resize(f[40:265, spot - 200:spot + 200], (W, H), interpolation=cv2.INTER_CUBIC)  # closer to the pile
        cv2.putText(f, "DRAWN DEMO SCENE", (10, H - 12), cv2.FONT_HERSHEY_SIMPLEX, .45, (235, 235, 235), 1, cv2.LINE_AA)
        w.write(f)
    w.release()
    # browsers need H.264
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(out)], check=True)
    raw.unlink()


def still_of(clip: Path, last: bool = True) -> bytes:
    import cv2

    cap = cv2.VideoCapture(str(clip))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, cap.get(cv2.CAP_PROP_FRAME_COUNT) - 1) if last else 0)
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
        (d / "after.jpg").write_bytes(still_of(d / "clip.mp4", last=False))  # the empty street, for the live demo
        meta = {"camera_id": cams[i % len(cams)], "onset_ts": "2026-01-01T00:00:00Z", "onset_sec": 10.0,
                "dump_type": ["static", "dynamic"][i % 2], "confidence": round(0.9 - 0.1 * (i % 5), 2),
                "bbox": [220 + 70 * (i % 3), 165, 60, 45], "size_estimate": ["small", "medium", "large"][i % 3],
                "source": "file", "model": "synthetic"}
        (d / "meta.json").write_text(json.dumps(meta))


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--if-empty", action="store_true", help="do nothing if the database already has events")
    p.add_argument("--export", type=Path, help="write synthetic events to this folder instead of seeding")
    p.add_argument("--synthetic", type=int, default=0, help="seed this many synthetic events, e.g. 20 for the review timing test")
    args = p.parse_args(argv)
    if args.export:
        return make_synthetic(args.export)
    if args.if_empty and query("SELECT COUNT(*) AS n FROM events")[0]["n"]:
        return print("database already has events; not seeding")

    dirs = [] if args.synthetic else sorted(d for d in EVENTS.glob("*") if (d / "meta.json").is_file())
    tmp = None
    if not dirs:
        tmp = Path(tempfile.mkdtemp())
        make_synthetic(tmp, args.synthetic or 3)
        dirs = sorted(tmp.iterdir(), key=lambda d: int(d.name.removeprefix('synthetic')))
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
