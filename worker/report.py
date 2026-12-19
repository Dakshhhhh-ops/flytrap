"""Report a pile from a photo, for waste no camera saw (a walk-by, a 311 call, a pilot).

    python -m worker.report --photo pile.jpg --camera campus-gate --since 2026-12-15T09:00+05:30 --size medium

The photo is blurred like a camera clip and lands in the review queue with source "manual". --since is when the
waste appeared, as well as anyone can say; the dump-to-clean time counts from there. Add the place to
api/cameras.json first to give it a name and a map pin.
"""
import argparse
from datetime import datetime

import cv2

from worker.run import blur_frame, encode_h264, post_event, shrink, yolo_detector


def report(photo, camera, since, size, api, detect, client=None):
    if since.tzinfo is None:
        since = since.astimezone()
    frame = cv2.imread(photo)
    if frame is None:
        raise SystemExit(f"cannot read {photo}")
    frame = shrink(frame)
    frame = blur_frame(frame, detect(frame))
    h, w = frame.shape[:2]
    meta = {"camera_id": camera, "onset_ts": since.isoformat(), "onset_sec": 0.0, "dump_type": "unknown",
            "confidence": 1.0, "bbox": None, "size_estimate": size, "source": "manual", "model": "none"}
    still = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
    return post_event(api, meta, encode_h264([frame] * 10, 5, w, h), still, client)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--photo", required=True)
    p.add_argument("--camera", required=True, help="id of the place in api/cameras.json")
    p.add_argument("--since", required=True, type=datetime.fromisoformat, help="when the waste appeared, ISO time")
    p.add_argument("--size", choices=["small", "medium", "large"], default="medium")
    p.add_argument("--api", default="http://localhost:8000")
    a = p.parse_args()
    print("event", report(a.photo, a.camera, a.since, a.size, a.api, yolo_detector()))
