"""MIVIA-IWDD loader.

Annotation format (MiviaLab/IllegalWasteDumping), one JSON per video:
  {"label": "true"|"false", "timestamp": <onset s, -1 if negative>,
   "metadata": {"video_id": "vid0012.mp4", "frame_rate": 59.94, "duration": 15.63,
                "event_type": "static dumping"|"dynamic dumping"|"normal", ...}}
Label quirks, the vid0481 exclusion and the camera groups (ml/camera_groups_train399.json) come from
watch-the-act-iwdd (https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence, Angad Bajwa).
"""
import json
import os
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2

DEFAULT_ROOT = "C:/data/mivia-iwdd"
SPLIT_DIRS = {"train": ("train", "TRAINING_SET"), "test": ("test", "VALIDATION_SET", "TEST_SET")}
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}
EXCLUDE = {"vid0481"}  # onset annotated after the last frame (watch-the-act-iwdd)
GROUPS_FILE = Path(__file__).with_name("camera_groups_train399.json")


@dataclass
class Video:
    path: str
    camera_id: str
    label: int
    onset_sec: float | None
    dump_type: str  # static | dynamic | normal | unknown
    fps: float
    n_frames: int

    @property
    def id(self) -> str:
        return Path(self.path).stem


@lru_cache(None)
def _camera_groups() -> dict:
    return json.loads(GROUPS_FILE.read_text()) if GROUPS_FILE.exists() else {}


def probe(path) -> tuple[float, int]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise OSError(f"cannot open video {path}")
    fps, n = cap.get(cv2.CAP_PROP_FPS) or 0.0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    return fps, n


def _records(obj, stem):
    """Yield (video_name, record) from one JSON file: a single record, a list, or {video_id: record}."""
    if isinstance(obj, list):
        for r in obj:
            yield None, r
    elif isinstance(obj, dict) and "label" in obj:
        yield stem, obj
    elif isinstance(obj, dict):
        for k, r in obj.items():
            if isinstance(r, dict) and "label" in r:
                yield k, r


def _parse_label(x) -> int:
    if isinstance(x, str):
        x = x.strip().lower()
        if x in ("true", "1", "dumping", "positive", "yes"):
            return 1
        if x in ("false", "0", "no dumping", "normal", "negative", "no"):
            return 0
        raise ValueError(f"unknown label {x!r}")
    return int(bool(x))


def _dump_type(event_type: str, label: int) -> str:
    e = (event_type or "").lower()
    return "static" if "static" in e else "dynamic" if "dynamic" in e else ("normal" if not label else "unknown")


def split_dir(root, split) -> Path:
    root = Path(root or os.environ.get("MIVIA_ROOT", DEFAULT_ROOT))
    for name in SPLIT_DIRS[split]:
        if (root / name).is_dir():
            return root / name
    raise FileNotFoundError(f"no {' or '.join(SPLIT_DIRS[split])} folder under {root} "
                            f"(set MIVIA_ROOT; download from https://github.com/MiviaLab/IllegalWasteDumping)")


def load_split(root=None, split="train") -> list[Video]:
    """Videos of `split` that have both a video file and an annotation. Works on a partial download."""
    base = split_dir(root, split)
    files = {p.stem: p for p in base.rglob("*") if p.suffix.lower() in VIDEO_EXT}
    jsons = sorted(base.rglob("*.json"))
    if not jsons:
        raise FileNotFoundError(f"no JSON annotations under {base}")
    if not files:
        raise FileNotFoundError(f"no video files ({', '.join(sorted(VIDEO_EXT))}) under {base}")
    groups, out, missing = _camera_groups(), [], []
    for jf in jsons:
        for name, r in _records(json.loads(jf.read_text()), jf.stem):
            m = r.get("metadata", {})
            stem = Path(m.get("video_id") or r.get("video") or r.get("video_id") or name or jf.stem).stem
            if stem in EXCLUDE:
                continue
            if stem not in files:
                missing.append(stem)
                continue
            label = _parse_label(r["label"])
            fps, n = probe(files[stem])
            fps = fps or float(m.get("frame_rate", 0)) or 25.0
            onset = None
            if label:
                if "timestamp" in r:
                    onset = float(r["timestamp"])
                elif "onset_sec" in r:
                    onset = float(r["onset_sec"])
                elif "onset_frame" in r:
                    onset = float(r["onset_frame"]) / fps
                if onset is not None and onset < 0:
                    onset = None
            # shortcut: videos outside the vendored train399 groups get their own camera, fine for the official
            # test split (never cross-validated); recluster first frames if CV ever runs on other data
            cam = str(r.get("camera_id") or (f"g{groups[stem]}" if stem in groups else f"solo-{stem}"))
            out.append(Video(str(files[stem]), cam, label, onset, _dump_type(m.get("event_type", ""), label), fps, n))
    if missing:
        warnings.warn(f"{len(missing)} annotations in {base} have no video yet, e.g. {missing[:3]}")
    if not out:
        raise FileNotFoundError(f"no annotated videos found under {base}")
    return sorted(out, key=lambda v: v.id)
