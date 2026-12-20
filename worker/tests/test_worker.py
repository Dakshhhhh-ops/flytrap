import json
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import cv2
import httpx
import numpy as np
import pytest

from worker import run

# the SystemExit with which the stream below ends a reader thread
pytestmark = pytest.mark.filterwarnings(r"ignore:Exception in thread .*_run:pytest.PytestUnhandledThreadExceptionWarning")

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

    bad = tmp_path / "outbox" / "0"
    bad.mkdir()
    (bad / "meta.json").write_text("")  # damaged: the others are sent all the same
    ok = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "e2"})))
    run.flush_outbox("http://api.test", ok)
    assert list((tmp_path / "outbox").iterdir()) == [bad]

    refuse = httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(0) or httpx.Response(422)))
    calls.clear()
    run.post_event("http://api.test", {"camera_id": "cam-01"}, b"mp4", b"jpg", refuse)
    run.flush_outbox("http://api.test", refuse)
    assert len(calls) == 1 and len(list((tmp_path / "outbox" / "refused").iterdir())) == 1  # kept, not sent for ever


def test_heartbeat_sends_what_waits_in_the_outbox(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "OUTBOX", tmp_path / "outbox")
    monkeypatch.setattr(run.time, "sleep", lambda s: None)
    up, seen = [], []

    def api(req):
        seen.append(req.url.raw_path.decode())
        return httpx.Response(200, json={"id": "e"}) if up else httpx.Response(503)
    client, args = httpx.Client(transport=httpx.MockTransport(api)), SimpleNamespace(api="http://api.test/", camera="cam 1/a")
    run.post_event(args.api, {"camera_id": "cam-01"}, b"mp4", b"jpg", client)
    seen.clear()
    run.heartbeat(args, client)  # still down: nothing is sent, nothing is raised
    assert seen == ["/api/cameras/cam%201%2Fa/heartbeat"] and any((tmp_path / "outbox").iterdir())
    up.append(1)
    run.heartbeat(args, client)
    with run._flushing:  # wait for the sender
        assert seen[-1] == "/api/events" and not any((tmp_path / "outbox").iterdir())


def test_true_fps_does_not_trust_the_camera(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(run.time, "monotonic", lambda: clock[0])

    class Cap:
        def __init__(self, said, real, frames=10**6):
            self.said, self.real, self.left = said, real, frames

        def get(self, _):
            return self.said

        def grab(self):
            self.left -= 1
            clock[0] += 1 / self.real
            return self.left >= 0
    assert run.true_fps(Cap(25.0, 24.0)) == 25.0
    assert run.true_fps(Cap(0.0, 12.0)) == pytest.approx(12, abs=0.5)
    assert run.true_fps(Cap(90000.0, 15.0)) == pytest.approx(15, abs=0.5)
    assert run.true_fps(Cap(25.0, 25.0, frames=60)) is None


def test_moves_sees_a_small_far_person_but_not_noise():
    rng = np.random.default_rng(0)
    street = np.full((540, 960, 3), 110, np.uint8)
    a, b = (run.tiny(np.clip(street + rng.normal(0, 6, street.shape), 0, 255).astype(np.uint8)) for _ in range(2))
    assert not run.moves(a, b)
    street[300:340, 500:515] = 40  # 15 x 40 px, about 1 in 900 of the picture
    assert run.moves(a, run.tiny(street))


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
        if Stream.over:
            raise SystemExit
        self.i = Stream.i = 0

    def get(self, _):
        return 10.0

    def release(self):
        pass

    def read(self):
        time.sleep(0.005)
        while self.i >= Stream.limit and not Stream.over:
            time.sleep(0.005)
        if Stream.over:
            raise SystemExit  # ends the reader thread
        self.i = Stream.i = self.i + 1
        return True, np.full((32, 32, 3), divmod(self.i, 256) + (0,), np.uint8)


@pytest.fixture
def live(tmp_path, monkeypatch):
    """Stream instead of a camera, with frames kept exactly so that their numbers can be read back."""
    monkeypatch.setattr(Stream, "limit", float("inf"))
    monkeypatch.setattr(Stream, "over", False, raising=False)
    for k, v in {"RAW_TMP": tmp_path / "raw", "OUTBOX": tmp_path / "outbox", "true_fps": lambda cap: cap.get(0), "pack": lambda f: f,
                 "unpack": lambda f: f, "moves": lambda a, b: True, "RTSP_STEP_SEC": 1.0, "RTSP_BUFFER_SEC": 2.0,
                 "heartbeat": lambda args: None}.items():
        monkeypatch.setattr(run, k, v)
    written = []
    monkeypatch.setattr(run, "cv2", SimpleNamespace(**{**vars(cv2), "VideoCapture": Stream, "VideoWriter":
                        lambda *a: SimpleNamespace(write=lambda f: written.append(number(f)), release=lambda: None)}))
    yield SimpleNamespace(written=written, args=SimpleNamespace(source="rtsp://x", camera="cam-01", api="", min_confidence=0.0))
    Stream.over = True  # a reader left running would open a real stream next, and can crash Python as it exits
    readers = [t for t in threading.enumerate() if "(_run)" in t.name]
    for t in readers:
        t.join(10)
    assert not any(t.is_alive() for t in readers)


def number(f):
    return int(f[0, 0, 0]) * 256 + int(f[0, 0, 1])


def test_rtsp_keeps_reading_while_the_detector_is_busy(live):
    """A slow detector must get the newest frames next time, not fall further behind the stream."""
    read_at = []

    class Slow:
        def predict(self, path):
            read_at.append(time.perf_counter())
            if len(read_at) == 2:
                raise KeyboardInterrupt
            busy_until, stop = Stream.i + 150, time.monotonic() + 60
            while Stream.i < busy_until and time.monotonic() < stop:
                time.sleep(0.01)
            return []

    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(live.args, Slow(), stub_detect)
    assert max(b - a for a, b in zip(live.written, live.written[1:])) > 100  # 150 frames went by; the second window skipped ahead
    assert list(run.RAW_TMP.iterdir()) == []


def test_rtsp_alarm_late_in_the_window_is_sent_with_its_full_clip(live, monkeypatch):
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

    for k, v in {"RTSP_BUFFER_SEC": 4.0, "PRE_SEC": 1.0, "POST_SEC": 1.0, "handle_alarm": got}.items():
        monkeypatch.setattr(run, k, v)
    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(live.args, Late(), stub_detect)
    (frames, onset_idx), = sent
    ids = [number(f) for f in frames]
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


def test_rtsp_skips_still_windows_and_survives_a_detector_error(live, monkeypatch):
    beats, calls = [], []
    monkeypatch.setattr(run, "heartbeat", lambda args: beats.append(args.camera))
    moving = []
    monkeypatch.setattr(run, "moves", lambda a, b: bool(moving))

    class Flaky:
        def predict_window(self, path, shift):
            calls.append(shift)
            if len(calls) == 1:
                raise RuntimeError("out of memory")
            if len(calls) == 3:
                raise KeyboardInterrupt
            return []

    def wake():
        while len(beats) < 3:
            time.sleep(0.01)
        assert calls == []  # three windows without movement, none of them reached the detector
        moving.append(1)
    t = threading.Thread(target=wake)
    t.start()
    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(live.args, Flaky(), stub_detect)
    t.join()
    assert calls[:2] == [None, None] and calls[2] >= 1  # nothing is reused from the window that failed
    assert list(run.RAW_TMP.iterdir()) == []


def test_rtsp_waits_for_a_camera_that_is_off(live, monkeypatch):
    opened = []

    class Later(Stream):
        def __init__(self, url):
            super().__init__(url)
            opened.append(url)

        def get(self, _):
            return 10.0 if len(opened) > 2 else None  # true_fps: no frames yet
    monkeypatch.setattr(run.cv2, "VideoCapture", Later)
    real_sleep = time.sleep
    monkeypatch.setattr(run.time, "sleep", lambda s: real_sleep(min(s, 0.01)))

    class Stop:
        def predict(self, path):
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(live.args, Stop(), stub_detect)
    assert len(opened) == 3


def test_command_line(monkeypatch, capsys):
    jobs = []
    monkeypatch.setattr(run, "load_predictor", lambda *a: StubPredictor())
    monkeypatch.setattr(run, "yolo_detector", lambda: stub_detect)
    monkeypatch.setattr(run, "process_rtsp", lambda args, *a: jobs.append((args.camera, args.source)))
    monkeypatch.setenv("CAM2", "rtsp://user:secret@host/2")
    with pytest.raises(SystemExit):  # the stub returns at once, which counts as a stopped camera
        run.main(["--camera", "a", "--source", "rtsp://host/1", "--camera", "b", "--source", "env:CAM2"])
    assert sorted(jobs) == [("a", "rtsp://host/1"), ("b", "rtsp://user:secret@host/2")]
    for bad in (["--source", "rtsp://a", "--source", "rtsp://b"], ["--source", "env:NOT_SET"],
                ["--camera", "a", "--source", "x.mp4", "--camera", "b", "--source", "rtsp://b"], []):
        with pytest.raises(SystemExit) as e:
            run.main(bad)
        assert e.value.code == 2
    assert "secret" not in capsys.readouterr().out


def test_window_moves_by_exactly_the_shift_the_detector_is_told(live):
    """Scores of the last window are reused by that shift, so a window must not start a fraction of a second off."""
    cam = SimpleNamespace(fps=10.0, n=57, at=datetime(2026, 1, 1, tzinfo=timezone.utc), stretch=1, lock=threading.Lock(),
                          buf=[np.full((4, 4, 3), divmod(i, 256) + (0,), np.uint8) for i in range(57 - 32, 57)])
    run.RAW_TMP.mkdir()
    told = []
    _, frames, end, now = run.detect_window(cam, SimpleNamespace(predict_window=lambda p, s: told.append(s) or []), 30, 1)
    assert told == [2] and end == 50 and [number(f) for f in frames] == list(range(30, 50))  # 7 newest frames left out
    assert (cam.at - now).total_seconds() == pytest.approx(0.7)


def test_old_raw_window_is_deleted_even_if_the_camera_is_off(live, monkeypatch):
    run.RAW_TMP.mkdir()
    old, new = run.RAW_TMP / "old.mp4", run.RAW_TMP / "new.mp4"
    for f in (old, new):
        f.write_bytes(b"raw")
    os.utime(old, (0, 0))
    monkeypatch.setattr(run, "Camera", lambda *a: SimpleNamespace(lock=threading.Lock(), stretch=0, fps=0.0, n=0, moved=0, buf=[]))
    real_sleep = time.sleep

    def stop(s):
        if threading.current_thread() is threading.main_thread():
            raise KeyboardInterrupt
        real_sleep(s)  # reader threads of earlier tests
    monkeypatch.setattr(run.time, "sleep", stop)
    with pytest.raises(KeyboardInterrupt):
        run.process_rtsp(live.args, None, stub_detect)
    assert not old.exists() and new.exists()


def test_an_alarm_survives_a_moment_without_gpu_memory(monkeypatch):
    tries, sent = [], []
    monkeypatch.setattr(run.time, "sleep", lambda s: None)
    monkeypatch.setattr(run, "make_media", lambda *a: tries.append(1) or (b"mp4", b"jpg") if len(tries) else tries.append(1) or 1 / 0)
    monkeypatch.setattr(run, "post_event", lambda *a: sent.append(a) or "e")
    alarm = {"onset_sec": 1.0, "confidence": 0.9, "bbox": None, "dump_type": "static"}
    run.handle_alarm(alarm, [np.zeros((8, 8, 3), np.uint8)], 10.0, 0, datetime.now(timezone.utc),
                     SimpleNamespace(api="", camera="cam-01"), None, stub_detect, "rtsp")
    assert len(tries) == 2 and len(sent) == 1

