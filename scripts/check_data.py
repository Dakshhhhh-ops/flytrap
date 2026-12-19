"""Inspect a (possibly partial) MIVIA-IWDD download.

Usage: python scripts/check_data.py [root]   (default: $MIVIA_ROOT or C:/data/mivia-iwdd)
Prints per split: video/label counts, missing vidNNNN ids, videos without labels, labels without videos,
and videos that will not open or whose last frame cannot be read (truncated downloads).
"""
import os
import re
import sys
from pathlib import Path

import cv2

SPLITS = {"TRAINING_SET": 400, "VALIDATION_SET": 100}  # expected video counts
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}


def unreadable(path):
    """Return a reason string if the video cannot be opened or its last frame read, else None."""
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return "cannot open"
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if n <= 0:
            return "no frames"
        cap.set(cv2.CAP_PROP_POS_FRAMES, n - 1)
        ok, _ = cap.read()
        return None if ok else f"last frame {n - 1} unreadable"
    finally:
        cap.release()


def check_split(base, expected):
    vids = {p.stem: p for p in (base / "videos").glob("*") if p.suffix.lower() in VIDEO_EXT} \
        if (base / "videos").is_dir() else {}
    labels = {p.stem for p in (base / "labels").glob("*.json")} if (base / "labels").is_dir() else set()
    nums = sorted(int(m.group(1)) for s in vids if (m := re.fullmatch(r"vid(\d+)", s)))
    # ids are contiguous vidNNNN within a split; gaps below the highest present id are missing downloads
    missing = [f"vid{i:04d}" for i in range(nums[0], nums[-1] + 1) if f"vid{i:04d}" not in vids] if nums else []
    bad = {s: r for s, p in sorted(vids.items()) if (r := unreadable(p))}
    return {"videos": len(vids), "expected": expected, "labels": len(labels), "missing_ids": missing,
            "videos_without_labels": sorted(set(vids) - labels), "labels_without_videos": sorted(labels - set(vids)),
            "unreadable": bad, "id_range": (nums[0], nums[-1]) if nums else None}


def short(xs, k=8):
    return f"{len(xs)}" + (f": {', '.join(xs[:k])}{' ...' if len(xs) > k else ''}" if xs else "")


def main(root=None):
    root = Path(root or os.environ.get("MIVIA_ROOT", "C:/data/mivia-iwdd"))
    print(f"MIVIA-IWDD root: {root}")
    for split, expected in SPLITS.items():
        base = root / split
        if not base.is_dir():
            print(f"\n[{split}] folder missing")
            continue
        r = check_split(base, expected)
        print(f"\n[{split}]")
        print(f"  videos: {r['videos']} / {expected} expected   labels: {r['labels']}")
        print(f"  id range present: {r['id_range']}")
        print(f"  missing ids inside range: {short(r['missing_ids'])}")
        print(f"  videos without labels: {short(r['videos_without_labels'])}")
        print(f"  labels without videos: {short(r['labels_without_videos'])}")
        print(f"  unreadable/truncated: {len(r['unreadable'])}")
        for s, why in r["unreadable"].items():
            print(f"    {s}: {why}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
