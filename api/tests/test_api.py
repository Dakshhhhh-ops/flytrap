import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from api import main  # noqa: E402

MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture
def client(tmp_path, monkeypatch):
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


def test_approve_flow(client):
    eid = post(client, meta(hours_ago=2, size="large")).json()["id"]
    pending = client.get("/api/events?status=pending").json()
    assert [e["id"] for e in pending] == [eid]
    assert pending[0]["camera_name"] == "Demo cam 1"
    assert client.get(pending[0]["clip_url"]).content == MP4

    t = client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana", "note": "ok"}).json()
    assert t["status"] == "open" and t["event_id"] == eid
    assert t["priority"] == pytest.approx(6.0, abs=0.05)  # 2 h x large(3)
    assert client.get("/api/events?status=pending").json() == []
    assert client.post(f"/api/events/{eid}/approve", json={"reviewer": "ana"}).status_code == 409

    s = client.get("/api/stats").json()
    assert s["approved"] == 1 and s["open_tickets"] == 1
    assert s["median_minutes_dump_to_ticket"] == pytest.approx(120, abs=1)

    assert client.post(f"/api/tickets/{t['id']}/close").json()["status"] == "closed"
    assert client.get("/api/tickets?status=open").json() == []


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
    assert post(client, meta(), still=("s.png", JPG, "image/png")).status_code == 415
    assert client.get("/api/events").json() == []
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
