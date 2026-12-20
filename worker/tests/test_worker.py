import json
import subprocess
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest

from worker import run

FPS, W, H, DUR, ONSET = 10, 160, 120, 30, 15.0
PERSON = (40, 30, 80, 90)  # x1, y1, x2, y2 of the synthetic "person"


def checker(h, w):
    y, x = np.mgrid[0:h, 0:w]
    return (((x // 2 + y // 2) % 2) * 255).astype(np.uint8)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("v") / "synth.mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for _ in range(DUR * FPS):
        f = np.full((H, W, 3), 90, np.uint8)
        x1, y1, x2, y2 = PERSON
        f[y1:y2, x1:x2] = checker(y2 - y1, x2 - x1)[..., None]  # sharp texture = high variance
        vw.write(f)
    vw.release()
    return path


class StubPredictor:
    name = "stub-v0"

    def predict(self, video_path):
        return [{"onset_sec": ONSET, "confidence": 0.9, "bbox": [100, 80, 30, 20], "dump_type": "static"}]


def stub_detect(frame):
    return [PERSON]


def person_var(img):
    x1, y1, x2, y2 = PERSON
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[y1:y2, x1:x2].var()


def test_file_pipeline_posts_blurred_h264(video, tmp_path):
    seen = {}

    def handler(req):
        seen["path"] = req.url.path
        seen["body"] = req.read()
        seen["ctype"] = req.headers["content-type"]
        return httpx.Response(200, json={"id": "evt-1"})

    args = SimpleNamespace(camera="cam-01", source=video, api="http://api.test", min_confidence=0.0)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    meta = run.process_file(args, StubPredictor(), stub_detect, client)

    assert seen["path"] == "/api/events" and seen["ctype"].startswith("multipart/form-data")
    assert meta["camera_id"] == "cam-01" and meta["source"] == "file" and meta["model"] == "stub-v0"
    assert meta["onset_sec"] == ONSET and meta["dump_type"] == "static" and meta["bbox"] == [100, 80, 30, 20]
    assert meta["size_estimate"] == "medium" and meta["onset_ts"].endswith("Z")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(meta["onset_ts"])
    assert 15 <= age.total_seconds() < 60  # the dump is 15 s before the end of the recording, not "now"
    assert set(meta) == {"camera_id", "onset_ts", "onset_sec", "dump_type", "confidence", "bbox",
                         "size_estimate", "source", "model"}
    for name in (b'name="meta"', b'name="clip"', b'name="still"'):
        assert name in seen["body"]

    # pull the clip and still out of the multipart body
    boundary = seen["ctype"].split("boundary=")[1].encode()
    parts = {p.split(b'name="')[1].split(b'"')[0]: p.split(b"\r\n\r\n", 1)[1].rstrip(b"\r\n-")
             for p in seen["body"].split(b"--" + boundary) if b'name="' in p}
    sent = json.loads(parts[b"meta"])
    assert len(sent.pop("event_id")) == 32 and sent == meta
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(parts[b"clip"])

    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name:format=duration",
         "-of", "json", str(clip)], capture_output=True, check=True).stdout)
    assert probe["streams"][0]["codec_name"] == "h264"
    assert abs(float(probe["format"]["duration"]) - 20.0) < 0.5

    raw = cv2.VideoCapture(video).read()[1]
    out = cv2.VideoCapture(str(clip)).read()[1]
    still = cv2.imdecode(np.frombuffer(parts[b"still"], np.uint8), cv2.IMREAD_COLOR)
    assert person_var(raw) > 5000
    assert person_var(out) < 0.05 * person_var(raw)
    assert person_var(still) < 0.05 * person_var(raw)


def test_failed_post_goes_to_outbox_and_flushes(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "OUTBOX", tmp_path / "outbox")
    monkeypatch.setattr(run.time, "sleep", lambda s: None)
    calls = []
    fail = httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(r.read()) or httpx.Response(503)))
    assert run.post_event("http://api.test", {"camera_id": "cam-01"}, b"mp4", b"jpg", fail) is None
    saved, = (tmp_path / "outbox").iterdir()
    run.flush_outbox("http://api.test", fail)
    assert [d.name for d in (tmp_path / "outbox").iterdir()] == [saved.name]  # still there after a failed resend
    assert len(calls) == 6 and all(saved.name.encode() in c for c in calls)  # every try names the same event

    ok = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "e2"})))
    run.flush_outbox("http://api.test", ok)
    assert list((tmp_path / "outbox").iterdir()) == []


def test_size_estimate():
    assert run.size_estimate([0, 0, 10, 10], 100, 100) == "medium"
    assert run.size_estimate([0, 0, 5, 5], 100, 100) == "small"
    assert run.size_estimate([0, 0, 50, 50], 100, 100) == "large"
    assert run.size_estimate(None, 100, 100) == "medium"


def test_carry_boxes_covers_missed_frames():
    per = [[], [(1, 1, 2, 2)], [], [], []]
    assert run.carry_boxes(per, 1) == [[(1, 1, 2, 2)], [(1, 1, 2, 2)], [(1, 1, 2, 2)], [], []]


def test_missed_boxes_finds_movers_and_parked_vehicles():
    rng = np.random.default_rng(0)
    frames = []
    for i in range(40):
        f = np.full((240, 480, 3), 100, np.uint8) + rng.integers(0, 6, (240, 480, 3), dtype=np.uint8)
        f[20:80, 300:380] = 200  # parked, detected in frame 0 only
        f[150:200, i * 10:i * 10 + 50] = 220  # moving, never detected
        if i >= 30:
            f[180:230, 420:470] = 30  # waste left behind: must stay visible
        frames.append(f)
    out = run.missed_boxes(frames, [[(300, 20, 380, 80, True)]] + [[]] * 39, 10)

    def covered(i, x, y):
        return any(x1 <= x <= x2 and y1 <= y <= y2 for x1, y1, x2, y2 in out[i])
    assert covered(39, 340, 50) and covered(20, 225, 175)
    assert not covered(39, 445, 215) and not covered(20, 100, 50)


def test_post_sends_worker_token(monkeypatch):
    monkeypatch.setenv("FLYTRAP_WORKER_TOKEN", "w1")
    seen = []
    ok = httpx.Client(transport=httpx.MockTransport(
        lambda r: seen.append(r.headers.get("authorization")) or httpx.Response(200, json={"id": "e"})))
    assert run.post_event("http://api.test", {}, b"mp4", b"jpg", ok) == "e" and seen == ["Bearer w1"]


def test_read_window_shrinks_large_fast_video(tmp_path):
    p = str(tmp_path / "big.avi")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"MJPG"), 30, (1920, 1080))
    for i in range(90):
        vw.write(np.full((1080, 1920, 3), i, np.uint8))
    vw.release()
    frames, fps, onset_idx, scale = run.read_window(p, 2.0)
    assert (len(frames), fps, onset_idx, scale) == (45, 15.0, 30, 0.5) and frames[0].shape == (540, 960, 3)
    assert abs(int(frames[onset_idx][0, 0, 0]) - 60) <= 2  # still the frame at 2 s


class Stream:
    """Frames numbered 1, 2, 3... Never goes past `limit`, so a test decides how far the stream has got, not the clock."""
    limit = float("inf")

    def __init__(self, _):
        self.i = Stream.i = 0

    def get(self, _):
        return 10.0

    def read(self):
        time.sleep(0.005)
        while self.i >= Stream.limit:
            time.sleep(0.005)
        self.i = Stream.i = self.i + 1
        return True, np.full((32, 32, 3), divmod(self.i, 256) + (0,), np.uint8)


def test_rtsp_keeps_reading_while_the_detector_is_busy(tmp_path, monkeypatch):
    """A slow detector must get the newest frames next time, not fall further behind the stream."""
    read_at = []
    monkeypatch.setattr(Stream, "limit", float("inf"))

    class Slow:
        def predict(self, path):
            read_at.append(time.perf_counter())
            if len(read_at) == 2:
                raise KeyboardInterrupt
            busy_until, stop = Stream.i + 150, time.monotonic() + 60
            while Stream.i < busy_until and time.monotonic() < stop:
                time.sleep(0.01)
            return []

    last = []
    monkeypatch.setattr(run, "RAW_TMP", tmp_path / "raw")
    monkeypatch.setattr(run, "RTSP_BUFFER_SEC", 2.0)
    monkeypatch.setattr(run, "RTSP_STEP_SEC", 1.0)
    monkeypatch.setattr(run, "cv2", SimpleNamespace(**{**vars(cv2), "VideoCapture": Stream, "VideoWriter":
                        lambda *a: SimpleNamespace(write=lambda f: last.append(int(f[0, 0, 0]) * 256 + int(f[0, 0, 1])), release=lambda: None)}))
    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(SimpleNamespace(source="rtsp://x", camera="cam-01", api="", min_confidence=0.0), Slow(), stub_detect)
    assert max(b - a for a, b in zip(last, last[1:])) > 100  # 150 frames went by; the second window skipped ahead
    assert list((tmp_path / "raw").iterdir()) == []


def test_rtsp_alarm_late_in_the_window_is_sent_with_its_full_clip(tmp_path, monkeypatch):
    """A dump 0.2 s before the end of the first window, then a detector too slow to see it again."""
    class Late:
        calls = 0

        def predict(self, path):
            self.calls += 1
            if self.calls == 2:
                raise KeyboardInterrupt
            Stream.limit = 48  # the last frame the clip needs
            return [{"onset_sec": 3.8, "confidence": 0.9, "bbox": None, "dump_type": "static"}]

    sent = []
    monkeypatch.setattr(Stream, "limit", 40)  # exactly the first window

    def got(alarm, frames, fps, onset_idx, *a):
        sent.append((frames, onset_idx))
        Stream.limit = float("inf")

    monkeypatch.setattr(run, "RAW_TMP", tmp_path / "raw")
    for k, v in {"RTSP_BUFFER_SEC": 4.0, "RTSP_STEP_SEC": 1.0, "PRE_SEC": 1.0, "POST_SEC": 1.0}.items():
        monkeypatch.setattr(run, k, v)
    monkeypatch.setattr(run, "handle_alarm", got)
    monkeypatch.setattr(run, "cv2", SimpleNamespace(**{**vars(cv2), "VideoCapture": Stream, "VideoWriter":
                        lambda *a: SimpleNamespace(write=lambda f: None, release=lambda: None)}))
    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(SimpleNamespace(source="rtsp://x", camera="cam-01", api="", min_confidence=0.0), Late(), stub_detect)
    (frames, onset_idx), = sent
    ids = [int(f[0, 0, 0]) * 256 + int(f[0, 0, 1]) for f in frames]
    assert onset_idx == 10 and len(ids) == 20 and ids == list(range(ids[0], ids[0] + 20))  # 1 s each side, no gap


def test_photo_report_is_blurred_and_marked_manual(tmp_path):
    from worker.report import report
    photo = np.full((H, W, 3), 90, np.uint8)
    x1, y1, x2, y2 = PERSON
    photo[y1:y2, x1:x2] = checker(y2 - y1, x2 - x1)[..., None]
    cv2.imwrite(str(tmp_path / "p.png"), photo)
    seen = []
    ok = httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r.read()) or httpx.Response(200, json={"id": "e"})))
    since = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert report(str(tmp_path / "p.png"), "cam-01", since, "small", "http://api.test", stub_detect, ok) == "e"
    assert b'"source": "manual"' in seen[0] and b"2026-12-15T00:00:00+00:00" in seen[0]
    jpg = seen[0][seen[0].index(b"\xff\xd8\xff"):]
    assert person_var(cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)) < 0.05 * person_var(photo)
