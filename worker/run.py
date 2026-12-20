"""FlyTrap worker: video -> predictor alarm -> blurred clip + still -> POST /api/events.

Privacy rule: every frame is blurred in memory before it reaches ffmpeg or a jpg encoder.
"""
import argparse
import collections
import copy
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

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
STILL_WIDTH, STILL_PIXELS = 160, 3  # movement check on a tiny copy; 3 changed pixels let through all 249 labelled dumps
RATE_SKIP_SEC, RATE_SEC = 2.0, 5.0  # a new stream first delivers a burst; after that, count its frames this long
# raw RTSP windows go here (outside OneDrive/%TEMP% sync); one older than RAW_MAX_AGE was left by a crash and is wiped
RAW_MAX_AGE = 300
RAW_TMP = Path(os.environ.get("FLYTRAP_TMP", "C:/dev/flytrap-tmp" if os.name == "nt" else "/tmp/flytrap-tmp"))


def size_estimate(bbox, frame_w, frame_h):
    if not bbox:
        return "medium"  # no bbox from the model: neutral middle weight
    frac = bbox[2] * bbox[3] / float(frame_w * frame_h)
    return "small" if frac < SMALL_MAX else "medium" if frac < MEDIUM_MAX else "large"


def yolo_detector():
    from ultralytics import YOLO

    model, lock = YOLO(YOLO_WEIGHTS), threading.Lock()  # clips of two cameras can be blurred at the same time

    def detect(frame):
        with lock:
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


def auth():
    tok = os.environ.get("FLYTRAP_WORKER_TOKEN")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def post_event(api, meta, clip, still, client=None, retries=3):
    """POST multipart event; on final failure save to the outbox. Returns event id or None.
    Every try carries the same event_id, so a reply lost on the way back cannot create a second event."""
    meta = {"event_id": uuid.uuid4().hex, **meta}
    client = client or httpx.Client(timeout=60)
    files = {"clip": ("clip.mp4", clip, "video/mp4"), "still": ("still.jpg", still, "image/jpeg")}
    d = OUTBOX / meta["event_id"]
    for attempt in range(retries):
        try:
            r = client.post(f"{api.rstrip('/')}/api/events", data={"meta": json.dumps(meta)}, files=files, headers=auth())
            r.raise_for_status()
            return r.json()["id"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            print(f"POST failed ({attempt + 1}/{retries}): {e}")
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (413, 415, 422):
                d = OUTBOX / "refused" / meta["event_id"]  # the API will never take it: keep it, but stop resending
                break
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
    d.mkdir(parents=True, exist_ok=True)
    (d / "clip.mp4").write_bytes(clip)
    (d / "still.jpg").write_bytes(still)
    (d / "meta.tmp").write_text(json.dumps(meta))
    os.replace(d / "meta.tmp", d / "meta.json")  # last: flush_outbox takes a folder only once this exists
    print(f"saved to outbox: {d}")
    return None


def flush_outbox(api, client=None, retries=3):
    for f in sorted(OUTBOX.glob("*/meta.json")):
        d = f.parent
        try:
            clip, still = (d / "clip.mp4").read_bytes(), (d / "still.jpg").read_bytes()
            meta = {"event_id": d.name, **json.loads(f.read_text())}
        except (OSError, ValueError) as e:  # one damaged folder must not hold back the others
            print(f"cannot read {d}: {e}")
            continue
        eid = post_event(api, meta, clip, still, client, retries)
        print(d.name, "->", eid)
        if eid or (OUTBOX / "refused" / d.name).exists():  # only now: the saved copy may be the last one
            shutil.rmtree(d)


_flushing = threading.Lock()


def heartbeat(args, client=None):
    """Tell the API this camera is being watched. If that works, the API is back: send what waits in the outbox."""
    try:
        (client or httpx).post(f"{args.api.rstrip('/')}/api/cameras/{quote(args.camera, safe='')}/heartbeat",
                               headers=auth(), timeout=5).raise_for_status()
    except httpx.HTTPError as e:
        return print(f"{args.camera}: heartbeat failed: {e}")
    if any(OUTBOX.glob("*/meta.json")) and _flushing.acquire(blocking=False):
        def flush():
            try:
                flush_outbox(args.api, client, retries=1)
            finally:
                _flushing.release()
        threading.Thread(target=flush).start()


def load_predictor(kind, weights):
    if kind == "framediff":
        from ml.baselines import FrameDiffBaseline

        return FrameDiffBaseline()
    from ml.flytrap_model import load_flytrap

    return load_flytrap(weights) if weights else load_flytrap()


def handle_alarm(alarm, frames, fps, onset_idx, onset_ts, args, predictor, detect, source, client=None):
    for attempt in range(3):  # this dump is not looked at again, so a full GPU for a moment must not lose it
        try:
            clip, still = make_media(frames, fps, onset_idx, detect)
            break
        except Exception:
            if attempt == 2:
                raise
            traceback.print_exc()
            time.sleep(10)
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


def wipe_raw():
    """Delete raw windows left by a crash, of this worker or another one."""
    for f in RAW_TMP.glob("*.mp4"):
        try:
            if time.time() - f.stat().st_mtime > RAW_MAX_AGE:
                unlink_retry(f)
        except FileNotFoundError:
            pass  # another camera's thread was faster


def tiny(frame):
    h, w = frame.shape[:2]
    g = cv2.resize(frame, (STILL_WIDTH, max(1, round(h * STILL_WIDTH / w))), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(cv2.cvtColor(g, cv2.COLOR_BGR2GRAY), (3, 3), 0)


def moves(a, b):
    return np.count_nonzero(cv2.absdiff(a, b) > MOVE_DIFF) >= STILL_PIXELS


def pack(frame):
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])[1]


def unpack(jpg):
    return cv2.imdecode(jpg, cv2.IMREAD_COLOR)


def true_fps(cap):
    """Frames per second as they arrive; None if the stream ends. Cameras often report 0, 90000 or a rate they do not
    keep, and every time in a window is worked out from it. The reported rate is used if it is about right."""
    said, start, first, n = cap.get(cv2.CAP_PROP_FPS), time.monotonic(), None, 0
    while True:
        if not cap.grab():
            return None
        t = time.monotonic()
        if t - start < RATE_SKIP_SEC:
            continue
        if first is None:
            first = t
            continue
        n += 1
        if t - first >= RATE_SEC:
            break
    real = n / (t - first)
    if said > 0 and abs(real / said - 1) < 0.15:
        return said
    print(f"camera reports {said:g} frames per second but sends {real:.1f}; using that")
    return real


class Camera:
    """One live stream. A thread keeps its newest frames in memory, shrunk and as JPEG: raw, 40 s would be about 1 GB."""

    def __init__(self, name, source):
        self.name, self.source, self.lock = name, source, threading.Lock()
        self.fps, self.buf = 0.0, collections.deque(maxlen=1)
        self.n = 0  # frames kept so far
        self.at = None  # when the newest one arrived
        self.moved = 0  # n at the last frame in which something moved
        self.stretch = 0  # counts connections: times in a window that spans a gap would be wrong
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        """Keep reading while the detector is busy, so each window holds the newest frames."""
        while True:
            try:
                self._read()
            except Exception:
                traceback.print_exc()
            print(f"{self.name}: no stream; trying again in 5 s")
            time.sleep(5)

    def _read(self):
        cap = cv2.VideoCapture(self.source)
        try:
            src_fps = true_fps(cap)
            if not src_fps:
                return
            stride = frame_stride(src_fps)
            with self.lock:
                self.fps = src_fps / stride
                # a window ends up to a second before the newest frame, see detect_window
                self.buf = collections.deque(maxlen=int(RTSP_BUFFER_SEC * self.fps) + int(self.fps) + 2)
                self.stretch += 1
            past, seen = collections.deque(maxlen=max(1, round(MOVE_SEC * self.fps))), 0
            while True:
                ok, f = cap.read()
                if not ok:
                    return
                seen += 1
                if seen % stride:
                    continue
                f = shrink(f)
                small, jpg = tiny(f), pack(f)
                moving = len(past) < past.maxlen or moves(past[0], small)
                past.append(small)
                with self.lock:
                    self.buf.append(jpg)
                    self.n += 1
                    self.at = datetime.now(timezone.utc)
                    if moving:
                        self.moved = self.n
        finally:
            cap.release()


_gpu = threading.Lock()  # cameras take turns: the networks and the tracker are shared


def detect_window(cam, predictor, scored, stretch):
    """Run the detector on the newest window. Returns (alarms, packed frames, n at its end, time of its end)."""
    with cam.lock:
        if cam.stretch != stretch:
            return None  # reconnected while this camera waited for its turn
        # move on by whole seconds, so that scores of the previous window can be reused
        shift = None if scored is None else int((cam.n - scored) / cam.fps)
        end = cam.n if shift is None else scored + round(shift * cam.fps)
        stop = len(cam.buf) - (cam.n - end)
        frames = list(cam.buf)[max(0, stop - int(RTSP_BUFFER_SEC * cam.fps)):stop]
        now = cam.at - timedelta(seconds=(cam.n - end) / cam.fps)
    # predictor takes a path: raw window lives in a temp file only for this call
    fd, tmp = tempfile.mkstemp(suffix=".mp4", dir=RAW_TMP)
    os.close(fd)
    try:
        h, w = unpack(frames[0]).shape[:2]
        vw = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), cam.fps, (w, h))
        for fr in frames:
            vw.write(unpack(fr))
        vw.release()
        live = getattr(predictor, "predict_window", None)
        return (live(tmp, shift) if live else predictor.predict(tmp)), frames, end, now
    finally:
        unlink_retry(tmp)


def process_rtsp(args, predictor, detect):
    """Watch one camera until the process ends. An error costs one window, not the camera."""
    RAW_TMP.mkdir(parents=True, exist_ok=True)
    cam = Camera(args.camera, args.source)
    stretch, done, scored, last_alarm = 0, None, None, None  # done, scored: n at the last window looked at / scored
    next_wipe = 0.0
    while True:
        if time.monotonic() >= next_wipe:  # also while the camera is off or nothing moves
            wipe_raw()
            next_wipe = time.monotonic() + 60
        with cam.lock:
            if cam.stretch != stretch:
                stretch, done, scored = cam.stretch, None, None
            fps, waited = cam.fps, None if done is None else cam.n - done
            size = int(RTSP_BUFFER_SEC * fps)
            ready = stretch and len(cam.buf) >= size and (waited is None or waited >= int(RTSP_STEP_SEC * fps))
            still = cam.n - cam.moved >= size
            if ready:
                done = cam.n
        if not ready:
            time.sleep(0.1)
            continue
        if still:  # nothing moved in the whole window, so nothing was dumped: leave the GPU to other cameras
            print(f"{args.camera}: window skipped, nothing moved")
            heartbeat(args)
            continue
        if waited and waited / fps > RTSP_BUFFER_SEC - POST_SEC:
            print(f"WARNING: {args.camera}: too slow for this stream, {waited / fps:.0f} s since the last window")
        try:
            t0 = time.monotonic()
            with _gpu:
                found = detect_window(cam, predictor, scored, stretch)
            print(f"{args.camera}: window checked in {time.monotonic() - t0:.1f} s")
        except Exception:
            traceback.print_exc()
            print(f"{args.camera}: the detector failed on this window; going on with the next")
            scored = None
            continue
        if not found:
            continue
        alarms, frames, end, now = found
        done = scored = end
        heartbeat(args)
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
            while cam.n - end < short and cam.stretch == stretch and time.monotonic() < stop:
                time.sleep(0.1)
            with cam.lock:
                if cam.stretch == stretch and cam.n - end <= len(cam.buf):  # else send the shorter clip
                    frames += list(cam.buf)[len(cam.buf) - (cam.n - end):][:short]
        lo = max(0, onset_idx - int(PRE_SEC * fps))
        clip = [unpack(f) for f in frames[lo:onset_idx + int(POST_SEC * fps)]]
        # in the background, so that the stream stays watched while the clip is blurred and sent
        threading.Thread(target=handle_alarm, args=(
            alarm, clip, fps, onset_idx - lo, onset_ts, args, predictor, detect, "rtsp")).start()


def main(argv=None):
    p = argparse.ArgumentParser(description="FlyTrap worker")
    p.add_argument("--camera", action="append", help="camera id (default cam-01); repeat for each --source")
    p.add_argument("--source", action="append", help="video file or rtsp:// url, or env:NAME to read it from an environment "
                   "variable, which keeps a camera password off the command line; repeat to watch several streams")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--weights", default=None)
    p.add_argument("--predictor", choices=["flytrap", "framediff"], default="flytrap")
    p.add_argument("--min-confidence", type=float, default=0.0,
                   help="drop alarms below this; 0.8 gives about a seventh of the false alarms and finds 55%% of dumps instead of 77%%")
    p.add_argument("--flush-outbox", action="store_true")
    args = p.parse_args(argv)
    if args.flush_outbox:
        return flush_outbox(args.api)
    sources, cameras = args.source or [], args.camera or ["cam-01"]
    if not sources:
        p.error("--source is required")
    try:
        sources = [os.environ[s[4:]] if s.startswith("env:") else s for s in sources]
    except KeyError as e:
        p.error(f"environment variable {e} is not set")
    live = [s.startswith(("rtsp://", "rtsps://")) for s in sources]
    if len(set(cameras)) != len(sources):
        p.error("give every --source its own --camera")
    if len(sources) > 1 and not all(live):
        p.error("several sources at once only work for rtsp:// streams")
    predictor, detect = load_predictor(args.predictor, args.weights), yolo_detector()
    jobs = [argparse.Namespace(**{**vars(args), "camera": c, "source": s}) for c, s in zip(cameras, sources)]
    if not live[0]:
        return process_file(jobs[0], predictor, detect)
    getattr(predictor, "warm_up", lambda: None)()  # before reading: loading takes longer than a stream can wait
    detect(np.zeros((270, 480, 3), np.uint8))
    # each camera gets its own copy, which remembers its last window; the networks behind them are shared
    threads = [threading.Thread(target=process_rtsp, args=(j, copy.copy(predictor), detect), daemon=True) for j in jobs]
    for t in threads:
        t.start()
    while all(t.is_alive() for t in threads):
        time.sleep(1)
    raise SystemExit("a camera thread stopped")  # not expected; let the service manager restart the worker


if __name__ == "__main__":
    main()
