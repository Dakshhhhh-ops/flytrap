"""FlyTrap worker: video -> predictor alarm -> blurred clip + still -> POST /api/events.

Privacy rule: every frame is blurred in memory before it reaches ffmpeg or a jpg encoder.
"""
import argparse
import collections
import json
import os
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import httpx
import numpy as np

OUTBOX = Path(__file__).parent / "outbox"
PRE_SEC, POST_SEC = 10.0, 10.0
MAX_WIDTH, MAX_FPS = 960, 15  # frames are shrunk as they are read: 20 s of raw 1080p would fill several GB of RAM
# shortcut: area fractions picked by eye, tune on demo footage
SMALL_MAX, MEDIUM_MAX = 0.01, 0.05
BLUR_CLASSES = [0, 1, 2, 3, 5, 7]  # COCO: person, bicycle, car, motorcycle, bus, truck
MOVE_SEC, MOVE_DIFF, MOVE_AREA = 0.4, 14, 0.002  # what changes this much within 0.4 s, and covers 0.2% of the frame
PARKED_DIFF = 7  # mean grey-level change below which a vehicle seen earlier counts as still standing there
YOLO_WEIGHTS = "yolo11n.pt"
RTSP_BUFFER_SEC, RTSP_STEP_SEC, DEDUP_SEC = 40.0, 10.0, 60.0
BLUR_CONF = 0.10  # low on purpose: an extra blur costs nothing, a missed person is a privacy leak
DETECT_FPS = 10  # look for people this often; CARRY_SEC covers the frames in between
CARRY_SEC = 0.5  # each box also blurs this many seconds before and after, covering one-frame misses
# raw RTSP windows go here (outside OneDrive/%TEMP% sync), wiped at start so a crash leaves nothing behind
RAW_TMP = Path(os.environ.get("FLYTRAP_TMP", "C:/dev/flytrap-tmp" if os.name == "nt" else "/tmp/flytrap-tmp"))


def size_estimate(bbox, frame_w, frame_h):
    if not bbox:
        return "medium"  # no bbox from the model: neutral middle weight
    frac = bbox[2] * bbox[3] / float(frame_w * frame_h)
    return "small" if frac < SMALL_MAX else "medium" if frac < MEDIUM_MAX else "large"


def yolo_detector():
    from ultralytics import YOLO

    model = YOLO(YOLO_WEIGHTS)

    def detect(frame):
        r = model(frame, classes=BLUR_CLASSES, conf=BLUR_CONF, verbose=False)[0]
        # 5th value: is it a vehicle (may stand still and be missed later)
        return [(*map(int, b), c != 0) for b, c in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist())]

    return detect


def blur_frame(frame, boxes):
    """Pixelate then Gaussian-blur everything inside the x1,y1,x2,y2 boxes, each padded 10%."""
    h, w = frame.shape[:2]
    mask = np.zeros((h, w), bool)
    for x1, y1, x2, y2 in (b[:4] for b in boxes):
        px, py = int((x2 - x1) * 0.1), int((y2 - y1) * 0.1)
        mask[max(0, y1 - py):max(0, y2 + py), max(0, x1 - px):max(0, x2 + px)] = True
    if not mask.any():
        return frame
    cell = max(16, w // 40)  # coarse enough that a face close to the camera is a few flat blocks
    small = cv2.resize(frame, (max(1, w // cell), max(1, h // cell)), interpolation=cv2.INTER_AREA)
    soft = cv2.GaussianBlur(cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST), (51, 51), 0)
    return np.where(mask[..., None], soft, frame)


def shrink(frame):
    h, w = frame.shape[:2]
    return frame if w <= MAX_WIDTH else cv2.resize(frame, (MAX_WIDTH, round(h * MAX_WIDTH / w)), interpolation=cv2.INTER_AREA)


def frame_stride(fps):
    """Keep every n-th frame so that at most about MAX_FPS remain."""
    return max(1, round(fps / MAX_FPS))


def encode_h264(frames, fps, w, h):
    """Stream already-blurred BGR frames (any iterable) into ffmpeg; return browser-playable mp4 bytes."""
    fd, out = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
               "-s", f"{w}x{h}", "-r", f"{fps:.3f}", "-i", "-",
               "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
            for f in frames:
                ff.stdin.write(f.tobytes())
        if ff.returncode:
            raise RuntimeError(f"ffmpeg failed with code {ff.returncode}")
        return Path(out).read_bytes()
    finally:
        unlink_retry(out)


def carry_boxes(per_frame, k):
    """Union of boxes from frames i-k..i+k for each frame i."""
    return [[b for j in range(max(0, i - k), min(len(per_frame), i + k + 1)) for b in per_frame[j]]
            for i in range(len(per_frame))]


def missed_boxes(frames, found, fps):
    """Safety net for what the detector misses: moving regions, and vehicles it saw once that have not moved since."""
    h, w = frames[0].shape[:2]
    c = max(1, w // 120)  # work on a ~120 px wide grey copy
    size = (max(1, w // c), max(1, h // c))
    g = np.stack([cv2.GaussianBlur(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_AREA),
                                   (3, 3), 0) for f in frames]).astype(np.int16)
    n, k = len(g), max(1, round(MOVE_SEC * fps))
    out = [[] for _ in frames]
    for i in range(n):
        near = [np.abs(g[i] - g[j]) for j in (i - k, i + k) if 0 <= j < n]
        if not near:
            continue
        moving = cv2.dilate((np.minimum.reduce(near) > MOVE_DIFF).astype(np.uint8), np.ones((5, 5), np.uint8))
        for x, y, bw, bh, area in cv2.connectedComponentsWithStats(moving)[2][1:]:
            if area >= MOVE_AREA * moving.size:
                out[i].append((int(x * c), int(y * c), int((x + bw) * c), int((y + bh) * c)))
    for i, boxes in enumerate(found):
        for b in boxes:
            if len(b) > 4 and b[4]:
                part = g[:, max(0, b[1] // c):b[3] // c + 1, max(0, b[0] // c):b[2] // c + 1]
                if part.size:
                    for j in np.flatnonzero(np.abs(part - part[i]).mean((1, 2)) < PARKED_DIFF):
                        out[j].append(b[:4])
    return [list(set(b)) for b in out]


def make_media(frames, fps, onset_idx, detect):
    """frames: list of raw frames around the onset. Returns (clip_mp4_bytes, still_jpg_bytes)."""
    step = max(1, int(fps / DETECT_FPS))
    found = [detect(f) if i % step == 0 else [] for i, f in enumerate(frames)]
    boxes = [a + b for a, b in zip(carry_boxes(found, int(CARRY_SEC * fps)), missed_boxes(frames, found, fps))]
    i_still = min(len(frames) - 1, onset_idx + int(POST_SEC * fps) - 1)  # pile after the dump
    ok, jpg = cv2.imencode(".jpg", blur_frame(frames[i_still], boxes[i_still]), [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    h, w = frames[0].shape[:2]
    return encode_h264((blur_frame(f, b) for f, b in zip(frames, boxes)), fps, w, h), jpg.tobytes()


def read_window(path, onset_sec):
    """Read raw, shrunk frames onset-10s..onset+10s from a file. Returns (frames, fps, onset_idx, scale)."""
    cap = cv2.VideoCapture(path)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    stride, width = frame_stride(src_fps), cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    start = max(0, int((onset_sec - PRE_SEC) * src_fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    frames = []
    for i in range(int((PRE_SEC + POST_SEC) * src_fps)):
        if not cap.grab():
            break
        if i % stride:
            continue
        ok, f = cap.retrieve()
        if not ok:
            break
        frames.append(shrink(f))
    cap.release()
    if not frames:
        raise ValueError(f"no frames read from {path} at {onset_sec}s")
    return frames, src_fps / stride, (int(onset_sec * src_fps) - start) // stride, frames[0].shape[1] / width


def build_meta(camera_id, alarm, onset_ts, frame_w, frame_h, source, model):
    return {
        "camera_id": camera_id,
        "onset_ts": onset_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "onset_sec": round(float(alarm["onset_sec"]), 2),
        "dump_type": alarm.get("dump_type") or "unknown",
        "confidence": float(alarm.get("confidence", 0.0)),
        "bbox": alarm.get("bbox"),
        "size_estimate": size_estimate(alarm.get("bbox"), frame_w, frame_h),
        "source": source,
        "model": model,
    }


def post_event(api, meta, clip, still, client=None, retries=3):
    """POST multipart event; on final failure save to the outbox. Returns event id or None.
    Every try carries the same event_id, so a reply lost on the way back cannot create a second event."""
    meta = {"event_id": uuid.uuid4().hex, **meta}
    client = client or httpx.Client(timeout=60)
    tok = os.environ.get("FLYTRAP_WORKER_TOKEN")
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    files = {"clip": ("clip.mp4", clip, "video/mp4"), "still": ("still.jpg", still, "image/jpeg")}
    for attempt in range(retries):
        try:
            r = client.post(f"{api.rstrip('/')}/api/events", data={"meta": json.dumps(meta)}, files=files,
                            headers=headers)
            r.raise_for_status()
            return r.json()["id"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            print(f"POST failed ({attempt + 1}/{retries}): {e}")
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
    d = OUTBOX / meta["event_id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps(meta))
    (d / "clip.mp4").write_bytes(clip)
    (d / "still.jpg").write_bytes(still)
    print(f"saved to outbox: {d}")
    return None


def flush_outbox(api, client=None):
    import shutil

    for d in sorted(OUTBOX.glob("*")) if OUTBOX.exists() else []:
        meta = json.loads((d / "meta.json").read_text())
        clip, still = (d / "clip.mp4").read_bytes(), (d / "still.jpg").read_bytes()
        eid = post_event(api, {"event_id": d.name, **meta}, clip, still, client)
        print(d.name, "->", eid)
        if eid:  # only now: the saved copy may be the last one
            shutil.rmtree(d)


def load_predictor(kind, weights):
    if kind == "framediff":
        from ml.baselines import FrameDiffBaseline

        return FrameDiffBaseline()
    from ml.flytrap_model import load_flytrap

    return load_flytrap(weights) if weights else load_flytrap()


def handle_alarm(alarm, frames, fps, onset_idx, onset_ts, args, predictor, detect, source, client=None):
    clip, still = make_media(frames, fps, onset_idx, detect)
    h, w = frames[0].shape[:2]
    meta = build_meta(args.camera, alarm, onset_ts, w, h, source, getattr(predictor, "name", "flytrap-v1"))
    eid = post_event(args.api, meta, clip, still, client)
    print(f"alarm at {meta['onset_sec']}s conf {meta['confidence']:.2f} -> event {eid}")
    return meta


def process_file(args, predictor, detect, client=None):
    started = datetime.now(timezone.utc)
    alarms = predictor.predict(args.source)
    if not alarms:
        print("no alarm")
        return None
    alarm = alarms[0]  # contract: at most one alarm per video
    if alarm["confidence"] < args.min_confidence:
        print(f"alarm at {alarm['onset_sec']}s dropped: confidence {alarm['confidence']:.2f} is below the minimum")
        return None
    frames, fps, onset_idx, scale = read_window(args.source, alarm["onset_sec"])
    if alarm.get("bbox"):
        alarm = {**alarm, "bbox": [round(v * scale) for v in alarm["bbox"]]}  # in pixels of the stored clip
    # a file does not say when it was filmed: treat it as a recording that ended when the worker started
    cap = cv2.VideoCapture(args.source)
    length = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 25.0)
    cap.release()
    onset_ts = started - timedelta(seconds=max(0.0, length - alarm["onset_sec"]))
    return handle_alarm(alarm, frames, fps, onset_idx, onset_ts, args, predictor, detect, "file", client)


def unlink_retry(path, tries=10):
    """Windows keeps a file locked while any VideoCapture holds it; retry briefly instead of leaking it."""
    for _ in range(tries):
        try:
            Path(path).unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.2)
    print(f"WARNING: could not delete raw temp file {path}")


def process_rtsp(args, predictor, detect):
    RAW_TMP.mkdir(parents=True, exist_ok=True)
    for old in RAW_TMP.glob("*.mp4"):  # leftovers from a crash hold raw footage
        unlink_retry(old)
    getattr(predictor, "warm_up", lambda: None)()  # before reading: loading takes longer than the stream can wait
    detect(np.zeros((270, 480, 3), np.uint8))
    cap = cv2.VideoCapture(args.source)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    stride = frame_stride(src_fps)
    fps = src_fps / stride
    buf = collections.deque(maxlen=int(RTSP_BUFFER_SEC * fps))
    step, n, done, last_alarm, lock = int(RTSP_STEP_SEC * fps), 0, None, None, threading.Lock()

    def read():
        """Keep reading while the detector is busy, so each window holds the newest frames."""
        nonlocal cap, n, done
        seen = 0
        while True:
            ok, f = cap.read()
            if not ok:
                print("stream ended or dropped; reconnecting in 5 s")
                time.sleep(5)
                cap = cv2.VideoCapture(args.source)
                with lock:
                    buf.clear()  # times in a window that spans the gap would be wrong
                    done = None
                continue
            seen += 1
            if seen % stride:
                continue
            f = shrink(f)
            with lock:
                buf.append(f)
                n += 1

    threading.Thread(target=read, daemon=True).start()
    while True:
        with lock:
            ready = len(buf) == buf.maxlen and (done is None or n - done >= step)
            if ready:
                # move on by whole seconds, so that scores of the previous window can be reused
                shift = None if done is None else int((n - done) / fps)
                end = n if shift is None else done + round(shift * fps)
                frames = list(buf)[:len(buf) - (n - end)]
                now = datetime.now(timezone.utc) - timedelta(seconds=(n - end) / fps)
                if shift and shift > RTSP_BUFFER_SEC - POST_SEC:
                    print(f"WARNING: detector is too slow for this stream, {shift} s since the last window")
                done = end
        if not ready:
            time.sleep(0.1)
            continue
        # predictor takes a path: raw window lives in a temp file only for this call
        fd, tmp = tempfile.mkstemp(suffix=".mp4", dir=RAW_TMP)
        os.close(fd)
        try:
            h, w = frames[0].shape[:2]
            vw = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
            for fr in frames:
                vw.write(fr)
            vw.release()
            live = getattr(predictor, "predict_window", None)
            alarms = live(tmp, shift) if live else predictor.predict(tmp)
        finally:
            unlink_retry(tmp)
        if not alarms or alarms[0]["confidence"] < args.min_confidence:
            continue
        alarm = alarms[0]
        onset_idx = int(alarm["onset_sec"] * fps)
        onset_ts = now - timedelta(seconds=(len(frames) - onset_idx) / fps)
        if last_alarm and abs((onset_ts - last_alarm).total_seconds()) < DEDUP_SEC:
            continue
        last_alarm = onset_ts
        short = onset_idx + int(POST_SEC * fps) - len(frames)
        if short > 0:  # late in the window: wait for the rest of the clip, the next window may start after this dump
            stop = time.monotonic() + 2 * POST_SEC
            while n - end < short and time.monotonic() < stop:
                time.sleep(0.1)
            with lock:
                if n - end <= len(buf):  # else the stream dropped or moved on too far: send the shorter clip
                    frames += list(buf)[len(buf) - (n - end):][:short]
        lo = max(0, onset_idx - int(PRE_SEC * fps))
        # in the background, so that the stream stays watched while the clip is blurred and sent
        threading.Thread(target=handle_alarm, args=(
            alarm, frames[lo:onset_idx + int(POST_SEC * fps)], fps, onset_idx - lo, onset_ts,
            args, predictor, detect, "rtsp")).start()


def main(argv=None):
    p = argparse.ArgumentParser(description="FlyTrap worker")
    p.add_argument("--camera", default="cam-01")
    p.add_argument("--source", help="video file or rtsp:// url")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--weights", default=None)
    p.add_argument("--predictor", choices=["flytrap", "framediff"], default="flytrap")
    p.add_argument("--min-confidence", type=float, default=0.0,
                   help="drop alarms below this; 0.8 gives about a seventh of the false alarms and finds 55%% of dumps instead of 77%%")
    p.add_argument("--flush-outbox", action="store_true")
    args = p.parse_args(argv)
    if args.flush_outbox:
        return flush_outbox(args.api)
    if not args.source:
        p.error("--source is required")
    predictor, detect = load_predictor(args.predictor, args.weights), yolo_detector()
    if args.source.startswith("rtsp://"):
        process_rtsp(args, predictor, detect)
    else:
        process_file(args, predictor, detect)


if __name__ == "__main__":
    main()
