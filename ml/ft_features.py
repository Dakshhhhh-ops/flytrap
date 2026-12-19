"""Per-video, scene-agnostic act features for FlyTrap, cached to disk.

Every ~0.25 s we record who is acting (YOLO + ByteTrack people/vehicles/carried bags) and
what the act leaves behind (a dual-background "static blob": pixels that differ from the
long-term background but are not moving, outside any actor box). Nothing here encodes how
the scene looks, only counts and area fractions.
"""
import hashlib
import os

import cv2
import numpy as np

FEAT_VERSION = 1
SAMPLE_FPS = 4.0
CACHE_DIR = os.environ.get("FLYTRAP_CACHE", "C:/data/flytrap-cache")
YOLO_WEIGHTS = os.environ.get("FLYTRAP_YOLO", "yolo11n.pt")

PERSON, VEHICLES, CARRY = {0}, {1, 2, 3, 5, 7}, {24, 26, 28}  # COCO ids
CHANNELS = ["n_person", "n_vehicle", "n_carry", "person_area", "vehicle_area",
            "motion", "static", "static_near_actor", "track_exits"]

_yolo = None


def _detector():
    global _yolo
    if _yolo is None:
        from ultralytics import YOLO
        _yolo = YOLO(YOLO_WEIGHTS)
    return _yolo


def _cache_path(video_path, use_yolo):
    st = os.stat(video_path)
    key = f"{os.path.abspath(video_path)}|{st.st_size}|{FEAT_VERSION}|{use_yolo}"
    return os.path.join(CACHE_DIR, hashlib.sha1(key.encode()).hexdigest() + ".npz")


def extract(video_path, use_yolo=True, cache=True):
    """Returns dict: x (S, C) per-second features, bbox (S, 4) static-blob box in pixels, size (W, H)."""
    path = _cache_path(video_path, use_yolo)
    if cache and os.path.exists(path):
        d = np.load(path)
        return {"x": d["x"], "bbox": d["bbox"], "size": tuple(d["size"])}
    out = _extract(video_path, use_yolo)
    if cache:
        os.makedirs(CACHE_DIR, exist_ok=True)
        np.savez_compressed(path, x=out["x"], bbox=out["bbox"], size=np.array(out["size"]))
    return out


def _extract(video_path, use_yolo):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise IOError(f"cannot open {video_path}")
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    sw = 320
    sh = max(1, round(H * sw / max(W, 1)))
    sx, sy = sw / W, sh / H
    # long-term (~60 s) vs short-term (~2 s) background: static = long fg and not short fg
    bg_long = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=25, detectShadows=False)
    bg_short = cv2.createBackgroundSubtractorMOG2(history=50, varThreshold=25, detectShadows=False)
    # MOG2 absorbs a new mode into the background once its weight passes ~0.1, i.e. after ~0.1/lr samples
    lr_long, lr_short = 0.1 / (SAMPLE_FPS * 60), 0.1 / (SAMPLE_FPS * 2)
    kernel = np.ones((3, 3), np.uint8)
    heat = np.zeros((sh, sw), np.float32)  # where actors were recently
    rows, boxes, secs, last_seen = [], [], [], {}
    next_t, i = 0.0, 0
    fps_meta = cap.get(cv2.CAP_PROP_FPS) or 25.0
    n = 0
    while cap.grab():
        ts = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if ts <= 0 and n > 0:  # some containers report no timestamps
            ts = n / fps_meta
        n += 1
        if ts + 1e-6 < next_t:
            continue
        next_t += 1 / SAMPLE_FPS
        ok, frame = cap.retrieve()
        if not ok:
            break
        small = cv2.GaussianBlur(cv2.resize(frame, (sw, sh)), (5, 5), 0)
        actor = np.zeros((sh, sw), np.uint8)
        cnt = [0, 0, 0]
        area = [0.0, 0.0]
        if use_yolo:
            r = _detector().track(frame, persist=(i > 0), tracker="bytetrack.yaml", verbose=False,
                                  classes=sorted(PERSON | VEHICLES | CARRY), conf=0.25)[0]
            b = r.boxes
            ids = b.id.int().tolist() if b.id is not None else [None] * len(b)
            for (x1, y1, x2, y2), c, tid in zip(b.xyxy.tolist(), b.cls.int().tolist(), ids):
                a = (x2 - x1) * (y2 - y1) / (W * H)
                if c in CARRY:
                    cnt[2] += 1
                    continue
                k = 0 if c in PERSON else 1
                cnt[k] += 1
                area[k] += a
                cv2.rectangle(actor, (int(x1 * sx), int(y1 * sy)), (int(x2 * sx), int(y2 * sy)), 1, -1)
                if tid is not None:
                    last_seen.setdefault(tid, [i, i])[1] = i
        fl = bg_long.apply(small, learningRate=lr_long) > 0
        fs = bg_short.apply(small, learningRate=lr_short) > 0
        static = (fl & ~fs & (actor == 0)).astype(np.uint8)
        static = cv2.morphologyEx(static, cv2.MORPH_OPEN, kernel)
        heat = np.maximum(heat * 0.92, cv2.dilate(actor, np.ones((15, 15), np.uint8)).astype(np.float32))
        s_area = static.mean()
        near = (static * (heat > 0.1)).mean()
        bbox = [0, 0, 0, 0]
        nc, _, stats, _ = cv2.connectedComponentsWithStats(static)
        if nc > 1:
            j = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            x, y, w, h = stats[j, :4]
            bbox = [x / sx, y / sy, w / sx, h / sy]
        rows.append(cnt + area + [fs.mean(), s_area, near, 0.0])
        boxes.append(bbox)
        secs.append(int(ts))
        i += 1
    cap.release()
    if not rows:
        raise IOError(f"no frames decoded from {video_path}")
    x = np.array(rows, np.float32)
    for first, last in last_seen.values():
        if last - first >= 2 and last + 1 < len(x):  # an actor track that ended before the video did
            x[last + 1, -1] += 1
    # aggregate samples to 1 s bins (mean); static-blob box taken from the last sample of each second
    secs = np.array(secs)
    S = secs.max() + 1
    xs = np.zeros((S, x.shape[1]), np.float32)
    bs = np.zeros((S, 4), np.float32)
    for s in range(S):
        m = secs == s
        if m.any():
            xs[s] = x[m].mean(0)
            bs[s] = np.array(boxes)[m][-1]
        elif s > 0:
            xs[s], bs[s] = xs[s - 1], bs[s - 1]
    return {"x": xs, "bbox": bs, "size": (W, H)}
