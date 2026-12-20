import json
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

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
