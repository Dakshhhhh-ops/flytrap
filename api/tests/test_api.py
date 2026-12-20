import csv
import io
import json
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qsl

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api import main  # noqa: E402


def _ffmpeg(args, ext):
    out = Path(tempfile.mkdtemp()) / f"x.{ext}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=5", *args,
                    str(out)], check=True)
    return out.read_bytes()


MP4 = _ffmpeg(["-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p"], "mp4")  # real H.264: the API ffprobes uploads
JPG = _ffmpeg(["-frames:v", "1"], "jpg")
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64  # right magic bytes, not a video


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("FLYTRAP_WORKER_TOKEN", raising=False)
    monkeypatch.delenv("FLYTRAP_REVIEWER_TOKEN", raising=False)
    monkeypatch.setattr(main, "DB", tmp_path / "t.db")
    monkeypatch.setattr(main, "CLIPS", tmp_path / "clips")
    return TestClient(main.app)


def meta(hours_ago=2.0, size="large", cam="cam-01"):
    ts = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
    return {"camera_id": cam, "onset_ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "onset_sec": 132.4,
            "dump_type": "static", "confidence": 0.83, "bbox": [1, 2, 3, 4], "size_estimate": size,
            "source": "file", "model": "flytrap-v1"}


def post(client, m, clip=("c.mp4", MP4, "video/mp4"), still=("s.jpg", JPG, "image/jpeg")):
    return client.post("/api/events", data={"meta": json.dumps(m)}, files={"clip": clip, "still": still})


def close(client, tid, weight=40, recovered=25, photo=JPG, who="ana", **kw):
    return client.post(f"/api/tickets/{tid}/close", data={"reviewer": who, "weight_kg": weight, "recovered_kg": recovered},
                       files={"after": ("a.jpg", photo, "image/jpeg")}, **kw)


def test_approve_flow(client):
    eid = post(client, meta(hours_ago=2, size="large")).json()["id"]
    pending = client.get("/api/events?status=pending").json()
    assert [e["id"] for e in pending] == [eid]
    assert pending[0]["camera_name"] == main.CAMERAS["cam-01"]["name"]
    assert client.get(pending[0]["clip_url"]).content == MP4

    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana", "note": "ok"}).json()
    assert t["status"] == "open" and t["event_id"] == eid
    assert t["priority"] == pytest.approx(12.0, abs=0.05)  # (2 h + 2) x large(3)
    assert client.get("/api/events?status=pending").json() == []
    assert client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana"}).status_code == 409

    s = client.get("/api/stats").json()
    assert s["approved"] == 1 and s["open_tickets"] == 1
    assert s["median_minutes_dump_to_ticket"] == pytest.approx(120, abs=1)

    assert close(client, t["id"]).json()["status"] == "closed"
    assert client.get("/api/tickets?status=open").json() == []


def test_retry_of_the_same_event_is_stored_once(client):
    m = {**meta(), "event_id": "a" * 32}
    assert [post(client, m).json()["id"] for _ in range(2)] == ["a" * 32] * 2
    assert len(client.get("/api/events").json()) == 1 and len(list(main.CLIPS.iterdir())) == 2
    client.post(f"/api/events/{m['event_id']}/approve", json={"reviewer": "ana"})
    assert post(client, m).json()["id"] == m["event_id"]  # arriving again after the review changes nothing
    assert client.get("/api/events?status=pending").json() == [] and len(client.get("/api/tickets").json()) == 1
    assert post(client, {**meta(), "event_id": "../x"}).status_code == 422


def test_dry_recyclables_go_first_and_repeat_dumps_show(client):
    def ticket(hours_ago, waste, cam="cam-01"):
        eid = post(client, meta(hours_ago, "medium", cam)).json()["id"]
        return client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana", "waste_type": waste}).json()

    mixed, mattress = ticket(6, "mixed"), ticket(4, "mattress", "cam-02")
    assert mattress["keep_dry"] and not mixed["keep_dry"] and mixed["earlier_dumps"] == 0
    assert [t["id"] for t in client.get("/api/tickets?status=open").json()] == [mattress["id"], mixed["id"]]

    done = close(client, mixed["id"]).json()
    assert done["clean_days"] < 0.01 and not done["dumped_again"]
    assert client.get("/api/stats").json()["still_clean"] == 1
    con = main.db()
    with con:  # the cleanup was three hours ago
        con.execute("UPDATE tickets SET closed_at = ? WHERE id = ?",
                    (main.iso(datetime.now(timezone.utc) - timedelta(hours=3)), mixed["id"]))
    con.close()
    assert ticket(1, "mixed", "cam-03")["earlier_dumps"] == 0  # another spot changes nothing
    assert client.get("/api/stats").json()["still_clean"] == 1
    assert ticket(1, "mixed")["earlier_dumps"] == 1
    again = next(t for t in client.get("/api/tickets?status=closed").json() if t["id"] == mixed["id"])
    assert again["dumped_again"] and again["clean_days"] == pytest.approx(2 / 24, abs=0.01)
    s = client.get("/api/stats").json()
    assert (s["cleanups"], s["still_clean"]) == (1, 0)


def test_reject_writes_hard_negative_and_audit(client):
    eid = post(client, meta()).json()["id"]
    r = client.post(f"/api/events/{eid}/reject", json={"reviewer": "bo", "reason": "duplicate"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    line = json.loads((main.DB.parent / "hard_negatives.jsonl").read_text().splitlines()[0])
    assert line["event_id"] == eid and line["reason"] == "duplicate"
    audit = main.query("SELECT who, what, reason FROM audit_log")
    assert [tuple(a) for a in audit] == [("bo", "rejected", "duplicate")]


def test_invalid_uploads_rejected(client):
    bad = meta()
    bad["confidence"] = 7
    assert post(client, bad).status_code == 422
    assert client.post("/api/events", data={"meta": "not json"},
                       files={"clip": ("c.mp4", MP4, "video/mp4"), "still": ("s.jpg", JPG, "image/jpeg")}).status_code == 422
    assert post(client, meta(), clip=("c.mp4", b"hello", "video/mp4")).status_code == 415
    assert post(client, meta(), clip=("c.mp4", FAKE_MP4, "video/mp4")).status_code == 415  # ffprobe check
    assert post(client, meta(), still=("s.png", JPG, "image/png")).status_code == 415
    assert client.get("/api/events").json() == []
    assert list(main.CLIPS.glob("*")) == []  # a rejected upload leaves no orphan file
    assert client.get("/clips/..%2Ft.db").status_code == 404


def test_hotspots(client):
    a = post(client, meta(cam="cam-02")).json()["id"]
    post(client, meta(cam="cam-02", hours_ago=1))
    client.post(f"/api/events/{a}/approve", json={"reviewer": "x"})
    h = {x["camera_id"]: x for x in client.get("/api/hotspots").json()}
    assert set(h) == {"cam-01", "cam-02", "cam-03"}
    assert h["cam-02"]["approved_count"] == 1 and h["cam-02"]["open_tickets"] == 1
    assert h["cam-02"]["last_event_ts"] is not None
    assert h["cam-01"]["approved_count"] == 0 and h["cam-01"]["last_event_ts"] is None


def test_tokens(client, monkeypatch):
    monkeypatch.setenv("FLYTRAP_WORKER_TOKEN", "w1")
    monkeypatch.setenv("FLYTRAP_REVIEWER_TOKEN", "r1")
    assert post(client, meta()).status_code == 401
    files = {"clip": ("c.mp4", MP4, "video/mp4"), "still": ("s.jpg", JPG, "image/jpeg")}
    eid = client.post("/api/events", data={"meta": json.dumps(meta())}, files=files,
                      headers={"Authorization": "Bearer w1"}).json()["id"]
    body, rev = {"reviewer": "ana"}, {"Authorization": "Bearer r1"}
    assert client.post(f"/api/events/{eid}/approve", json=body, headers={"Authorization": "Bearer w1"}).status_code == 401
    assert client.post(f"/api/events/{eid}/reject", json={**body, "reason": "other"}).status_code == 401
    t = client.post(f"/api/events/{eid}/approve", json=body, headers=rev).json()
    assert close(client, t["id"]).status_code == 401
    assert close(client, t["id"], headers=rev).status_code == 200


def test_clips_and_lists_need_the_reviewer_token(client, monkeypatch):
    post(client, meta())
    clip = client.get("/api/events").json()[0]["clip_url"]
    monkeypatch.setenv("FLYTRAP_REVIEWER_TOKEN", "r1")
    rev = {"Authorization": "Bearer r1"}
    for path in (clip, "/api/events", "/api/tickets", "/api/hotspots", "/api/stats"):
        assert client.get(path).status_code == 401 and client.get(path, headers=rev).status_code == 200
    assert client.post("/api/login").status_code == 401 and not client.cookies
    r = client.post("/api/login", headers=rev)
    assert r.status_code == 200 and "r1" not in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    assert client.get(clip).status_code == 200  # a <video> sends only the cookie
    assert client.get("/api/events").status_code == 401  # which opens nothing but the clips


def test_body_limit_before_parsing(client):
    big = b"\x00" * (main.MAX_BODY + 1)
    r = client.post("/api/events", content=big, headers={"Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413
    assert not main.CLIPS.exists() or list(main.CLIPS.glob("*")) == []


def test_review_is_atomic_and_close_is_audited(client, monkeypatch):
    eid = post(client, meta()).json()["id"]
    real_get_row = main.get_row

    def racing_get_row(e):  # a second reviewer decides between our status read and our update
        r = real_get_row(e)
        con = main.db()
        with con:
            con.execute("UPDATE events SET status = 'rejected' WHERE id = ?", (e,))
        con.close()
        return r

    monkeypatch.setattr(main, "get_row", racing_get_row)
    assert client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana"}).status_code == 409
    monkeypatch.setattr(main, "get_row", real_get_row)
    assert client.get("/api/tickets").json() == [] and main.query("SELECT * FROM audit_log") == []

    eid2 = post(client, meta()).json()["id"]
    t = client.post(f"/api/events/{eid2}/approve", json={"reviewer": "ana"}).json()
    assert close(client, t["id"], who="cy").status_code == 200
    audit = [tuple(a) for a in main.query("SELECT who, what, event_id FROM audit_log ORDER BY id")]
    assert audit == [("ana", "approved", eid2), ("cy", "ticket_closed", eid2)]


def test_reviewer_can_correct_the_size(client):
    eid = post(client, meta(hours_ago=2, size="small")).json()["id"]
    assert client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana", "size": "huge"}).status_code == 422
    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana", "size": "large"}).json()
    assert t["size_estimate"] == "large" and 11.9 < t["priority"] < 12.1
    assert main.query("SELECT note FROM audit_log")[0]["note"] == "[size small -> large]"


def test_cleanup_needs_proof_and_counts_the_waste(client):
    eid = post(client, meta(hours_ago=5)).json()["id"]
    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana", "waste_type": "mattress"}).json()
    assert (t["waste_type"], t["destination"], t["after_url"]) == ("mattress", "recycle", None)
    assert client.post(f"/api/tickets/{t['id']}/close", data={"reviewer": "a", "weight_kg": 5, "recovered_kg": 0}).status_code == 422
    assert close(client, t["id"], weight=0).status_code == 422
    assert close(client, t["id"], weight=float("nan")).status_code == 422
    assert close(client, t["id"], weight=10, recovered=11).status_code == 422
    assert close(client, t["id"], photo=b"not a photo").status_code == 415
    assert client.get("/api/stats").json()["kg_removed"] == 0
    done = close(client, t["id"], weight=40, recovered=25).json()
    assert client.get(done["after_url"]).content == JPG
    s = client.get("/api/stats").json()
    assert (s["kg_removed"], s["kg_recovered"]) == (40, 25) and s["median_hours_dump_to_clean"] == pytest.approx(5, abs=0.05)
    assert close(client, t["id"]).status_code == 404
    assert len(list(main.CLIPS.iterdir())) == 3  # clip, still, one after photo


def test_old_database_is_upgraded(client):
    import sqlite3
    con = sqlite3.connect(main.DB)
    con.execute("CREATE TABLE tickets (id TEXT PRIMARY KEY, event_id TEXT, status TEXT, created_at TEXT, closed_at TEXT)")
    con.commit(), con.close()
    assert client.get("/api/stats").json()["kg_removed"] == 0


def test_a_decision_made_by_mistake_can_be_undone(client):
    eid = post(client, meta()).json()["id"]
    who = {"reviewer": "ana"}
    assert client.post(f"/api/events/{eid}/undo", json=who).status_code == 409  # nothing decided yet
    client.post(f"/api/events/{eid}/approve", json=who)
    assert client.post(f"/api/events/{eid}/undo", json=who).json()["status"] == "pending"
    assert client.get("/api/tickets").json() == []
    client.post(f"/api/events/{eid}/reject", json={**who, "reason": "not_dumping"})
    client.post(f"/api/events/{eid}/undo", json=who)
    assert (main.DB.parent / "hard_negatives.jsonl").read_text() == ""  # it must not train the detector
    t = client.post(f"/api/events/{eid}/approve", json=who).json()
    close(client, t["id"])
    assert client.post(f"/api/events/{eid}/undo", json=who).status_code == 409  # the pile is gone, the record stays
    assert [tuple(a) for a in main.query("SELECT what, reason FROM audit_log ORDER BY id")] == [
        ("approved", None), ("undone", "was approved"), ("rejected", "not_dumping"), ("undone", "was rejected"),
        ("approved", None), ("ticket_closed", t["id"])]


def test_old_media_is_deleted_and_the_record_stays(client, monkeypatch):
    ids = [post(client, meta()).json()["id"] for _ in range(4)]
    client.post(f"/api/events/{ids[0]}/reject", json={"reviewer": "a", "reason": "other"})
    tickets = [client.post(f"/api/events/{i}/approve", json={"reviewer": "a"}).json() for i in ids[1:3]]
    close(client, tickets[0]["id"])
    assert main.purge() == 0  # all of it is recent
    old = main.iso(datetime.now(timezone.utc) - timedelta(days=main.KEEP_DAYS + 1))
    con = main.db()
    with con:
        con.execute("UPDATE events SET reviewed_at = ? WHERE reviewed_at IS NOT NULL", (old,))
        con.execute("UPDATE tickets SET closed_at = ? WHERE closed_at IS NOT NULL", (old,))
    con.close()
    real = main.Path.unlink
    monkeypatch.setattr(main.Path, "unlink", lambda *a, **k: (_ for _ in ()).throw(PermissionError("in use")))
    assert main.purge() == 0  # Windows: somebody is playing the clips
    monkeypatch.setattr(main.Path, "unlink", real)
    assert main.purge() == 3 and main.purge() == 0  # tried again: the rejected clip and still, and the clip of the finished cleanup
    by_id = {e["id"]: e for e in client.get("/api/events").json()}
    assert by_id[ids[0]]["clip_url"] is None and by_id[ids[0]]["still_url"] is None
    assert by_id[ids[1]]["clip_url"] is None
    for url in (by_id[ids[1]]["still_url"], by_id[ids[2]]["clip_url"], by_id[ids[3]]["clip_url"],
                client.get("/api/tickets?status=closed").json()[0]["after_url"]):
        assert client.get(url).status_code == 200
    assert client.post(f"/api/events/{ids[0]}/undo", json={"reviewer": "a"}).status_code == 409


def test_a_camera_that_stops_reporting_is_listed(client):
    assert client.get("/api/stats").json()["silent_cameras"] == []  # cameras nobody watches yet are not a fault
    for c in ("cam-01", "cam-02", "retired"):
        assert client.post(f"/api/cameras/{c}/heartbeat").json() == {"ok": True}
    con = main.db()
    with con:
        con.execute("UPDATE cameras SET seen_at = '2026-01-01T00:00:00Z' WHERE camera_id != 'cam-01'")
    con.close()
    assert [c["camera_id"] for c in client.get("/api/stats").json()["silent_cameras"]] == ["cam-02"]
    client.post("/api/cameras/cam-02/heartbeat")
    assert client.get("/api/stats").json()["silent_cameras"] == []


def test_tickets_export(client, monkeypatch):
    eid = post(client, meta()).json()["id"]
    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "=1+1", "waste_type": "mattress"}).json()
    close(client, t["id"], who="cy")
    row, = csv.DictReader(io.StringIO(client.get("/api/tickets.csv").content.decode("utf-8-sig")))
    assert (row["approved_by"], row["closed_by"], row["weight_kg"], row["waste_type"]) == ("'=1+1", "cy", "40.0", "mattress")
    monkeypatch.setenv("FLYTRAP_REVIEWER_TOKEN", "r1")
    assert client.get("/api/tickets.csv").status_code == 401
    assert client.post(f"/api/events/{eid}/undo", json={"reviewer": "a"}).status_code == 401


def test_every_upload_route_has_a_size_limit(client):
    for path in ("/api/tickets/x/close", "/api/events/x/approve", "/api/login"):
        r = client.post(path, content=b"0" * (main.MAX_STILL + main.SMALL_BODY + 1), headers={"Content-Type": "application/json"})
        assert r.status_code == 413


def test_waste_that_holds_water_is_flagged(client):
    for waste, wet in (("tyre", True), ("container", True), ("cups", True), ("furniture", True), ("cardboard", False)):
        eid = post(client, meta()).json()["id"]
        t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "a", "waste_type": waste}).json()
        assert (t["waste_type"], t["holds_water"], t["open311"]) == (waste, wet, None)  # Open311 is not configured


@pytest.fixture
def city(monkeypatch):
    """A mock Open311 server: keeps the forms it gets and answers with .status and .answer."""
    class Mock(BaseHTTPRequestHandler):
        def do_POST(self):
            srv.got.append((self.path, self.headers["Content-Type"], dict(parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))))
            self.send_response(srv.status)
            self.end_headers()
            self.wfile.write(json.dumps(srv.answer).encode())

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    srv.got, srv.status, srv.answer = [], 200, [{"service_request_id": "SR-7"}]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("OPEN311_URL", f"http://127.0.0.1:{srv.server_port}/v2")
    monkeypatch.setenv("OPEN311_API_KEY", "k")
    yield srv
    srv.shutdown()
    srv.server_close()


def test_open311_sends_the_ticket_and_keeps_the_id(client, city, monkeypatch):
    monkeypatch.setenv("FLYTRAP_PUBLIC_URL", "https://flytrap.example")
    eid = post(client, meta()).json()["id"]
    still = client.get(f"/api/events/{eid}").json()["still_url"].rsplit("/", 1)[1]
    assert client.get(f"/open311/v2/media/{still}").status_code == 404  # not approved yet
    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "Asha", "note": "private", "waste_type": "tyre"}).json()
    (path, kind, form), = city.got
    assert (path, kind) == ("/v2/requests.json", "application/x-www-form-urlencoded")
    assert (form["api_key"], form["service_code"], float(form["lat"]), float(form["long"])) == ("k", "illegal_dumping", t["lat"], t["lon"])
    assert form["media_url"] == f"https://flytrap.example/open311/v2/media/{still}"  # the blurred still, never the clip
    assert "tyre" in form["description"] and "Asha" not in form["description"] and "private" not in form["description"]
    assert client.get(f"/open311/v2/media/{still}").content[:3] == b"\xff\xd8\xff"
    saved, = client.get("/api/tickets").json()
    assert (saved["open311"], saved["open311_id"]) == ("sent", "SR-7")

    city.answer = [{"token": "tok-9"}]
    eid = post(client, meta()).json()["id"]
    assert client.post(f"/api/events/{eid}/approve", json={"reviewer": "a"}).json()["open311_id"] == "tok-9"


def test_open311_failure_never_blocks_the_ticket(client, city, monkeypatch):
    def approve():
        eid = post(client, meta()).json()["id"]
        r = client.post(f"/api/events/{eid}/approve", json={"reviewer": "a"})
        return r.status_code, r.json()["status"], r.json()["open311"], r.json()["open311_id"]
    city.status = 500
    assert approve() == (200, "open", "not sent", None)
    city.status, city.answer = 200, {"unexpected": 1}
    assert approve() == (200, "open", "not sent", None)
    monkeypatch.setenv("OPEN311_URL", "http://127.0.0.1:1")  # nothing listens there
    assert approve() == (200, "open", "not sent", None)
    assert len(client.get("/api/tickets").json()) == 3


def test_open311_feed_is_read_only_and_needs_the_code(client, monkeypatch):
    eid = post(client, meta()).json()["id"]
    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "a", "waste_type": "cups"}).json()
    r, = client.get("/open311/v2/requests.json?status=open").json()
    assert (r["service_request_id"], r["status"], r["service_code"], r["lat"], r["long"], r["media_url"]) == (
        t["id"], "open", "illegal_dumping", t["lat"], t["lon"], None)
    assert client.get("/open311/v2/requests.json?status=closed").json() == []
    assert client.post("/open311/v2/requests.json").status_code == 405
    monkeypatch.setenv("FLYTRAP_REVIEWER_TOKEN", "s")
    assert client.get("/open311/v2/requests.json").status_code == 401
