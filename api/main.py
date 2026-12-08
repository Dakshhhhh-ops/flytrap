import json
import os
import sqlite3
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

API_DIR = Path(__file__).resolve().parent
ROOT = API_DIR.parent
DB = Path(os.environ.get("FLYTRAP_DB", ROOT / "flytrap.db"))
CLIPS = Path(os.environ.get("FLYTRAP_CLIPS", ROOT / "clips"))
MAX_CLIP = 50 * 1024 * 1024
MAX_STILL = 5 * 1024 * 1024
SIZE_WEIGHT = {"small": 1, "medium": 2, "large": 3}
CAMERAS = {c["camera_id"]: c for c in json.loads((API_DIR / "cameras.json").read_text())}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, camera_id TEXT, onset_ts TEXT, onset_sec REAL,
  dump_type TEXT, confidence REAL, bbox TEXT, size_estimate TEXT, source TEXT, model TEXT,
  clip TEXT, still TEXT, status TEXT, created_at TEXT, reviewed_at TEXT);
CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, event_id TEXT, status TEXT, created_at TEXT, closed_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, who TEXT, what TEXT, event_id TEXT,
  reason TEXT, note TEXT, at TEXT);
"""


class Meta(BaseModel):
    camera_id: str = Field(min_length=1, max_length=64)
    onset_ts: datetime
    onset_sec: float = Field(ge=0)
    dump_type: Literal["static", "dynamic", "unknown"]
    confidence: float = Field(ge=0, le=1)
    bbox: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)
    size_estimate: Literal["small", "medium", "large"]
    source: Literal["file", "rtsp"]
    model: str = Field(max_length=64)


class Approve(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=2000)


class Reject(Approve):
    reason: Literal["not_dumping", "duplicate", "other"]


def now() -> str:
    return iso(datetime.now(timezone.utc))


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def query(sql: str, args=()) -> list[sqlite3.Row]:
    con = db()
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def cam(camera_id: str) -> dict:
    return CAMERAS.get(camera_id, {"name": camera_id, "lat": None, "lon": None})


def event_out(r: sqlite3.Row) -> dict:
    c = cam(r["camera_id"])
    return {"id": r["id"], "camera_id": r["camera_id"], "camera_name": c["name"], "lat": c["lat"], "lon": c["lon"],
            "onset_ts": r["onset_ts"], "dump_type": r["dump_type"], "confidence": r["confidence"],
            "size_estimate": r["size_estimate"], "status": r["status"], "clip_url": f"/clips/{r['clip']}",
            "still_url": f"/clips/{r['still']}", "created_at": r["created_at"], "reviewed_at": r["reviewed_at"]}


def ticket_out(r: sqlite3.Row) -> dict:
    c = cam(r["camera_id"])
    # age counts from the dump itself: waste that has sat longer is picked up first
    end = parse(r["closed_at"]) if r["closed_at"] else datetime.now(timezone.utc)
    age_hours = max(0.0, (end - parse(r["onset_ts"])).total_seconds() / 3600)
    return {"id": r["id"], "event_id": r["event_id"], "camera_id": r["camera_id"], "lat": c["lat"], "lon": c["lon"],
            "size_estimate": r["size_estimate"], "still_url": f"/clips/{r['still']}", "status": r["status"],
            "created_at": r["created_at"], "closed_at": r["closed_at"],
            "priority": round(age_hours * SIZE_WEIGHT[r["size_estimate"]], 3)}


TICKET_SQL = """SELECT t.*, e.camera_id, e.size_estimate, e.still, e.onset_ts
                FROM tickets t JOIN events e ON e.id = t.event_id"""

app = FastAPI(title="FlyTrap")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"ok": True}


def save_upload(f: UploadFile, ctype: str, magic_ok, limit: int, ext: str) -> str:
    if f.content_type != ctype:
        raise HTTPException(415, f"upload must be {ctype}")
    data = f.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"file larger than {limit} bytes")
    if not magic_ok(data):
        raise HTTPException(415, f"content is not {ctype}")
    name = f"{uuid.uuid4().hex}.{ext}"  # never use the client filename
    CLIPS.mkdir(parents=True, exist_ok=True)
    (CLIPS / name).write_bytes(data)
    return name


@app.post("/api/events")
def create_event(meta: str = Form(...), clip: UploadFile = File(...), still: UploadFile = File(...)):
    try:
        m = Meta.model_validate_json(meta)
    except ValidationError as e:
        raise HTTPException(422, json.loads(e.json()))
    clip_name = save_upload(clip, "video/mp4", lambda b: b[4:8] == b"ftyp", MAX_CLIP, "mp4")
    still_name = save_upload(still, "image/jpeg", lambda b: b[:3] == b"\xff\xd8\xff", MAX_STILL, "jpg")
    eid = uuid.uuid4().hex
    con = db()
    with con:
        con.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, m.camera_id, iso(m.onset_ts), m.onset_sec, m.dump_type, m.confidence,
                     json.dumps(m.bbox), m.size_estimate, m.source, m.model, clip_name, still_name,
                     "pending", now(), None))
    con.close()
    return {"id": eid}


@app.get("/api/events")
def list_events(status: Optional[Literal["pending", "approved", "rejected"]] = None):
    sql, args = "SELECT * FROM events", ()
    if status:
        sql, args = sql + " WHERE status = ?", (status,)
    return [event_out(r) for r in query(sql + " ORDER BY onset_ts DESC", args)]


def get_row(eid: str) -> sqlite3.Row:
    rows = query("SELECT * FROM events WHERE id = ?", (eid,))
    if not rows:
        raise HTTPException(404, "event not found")
    return rows[0]


@app.get("/api/events/{eid}")
def get_event(eid: str):
    return event_out(get_row(eid))


def review(eid: str, status: str, who: str, reason: Optional[str], note: str) -> str:
    if get_row(eid)["status"] != "pending":
        raise HTTPException(409, "event already reviewed")
    ts = now()
    con = db()
    with con:
        con.execute("UPDATE events SET status = ?, reviewed_at = ? WHERE id = ?", (status, ts, eid))
        con.execute("INSERT INTO audit_log (who, what, event_id, reason, note, at) VALUES (?,?,?,?,?,?)",
                    (who, status, eid, reason, note, ts))
    con.close()
    return ts


@app.post("/api/events/{eid}/approve")
def approve(eid: str, body: Approve):
    ts = review(eid, "approved", body.reviewer, None, body.note)
    tid = uuid.uuid4().hex
    con = db()
    with con:
        con.execute("INSERT INTO tickets VALUES (?,?,?,?,?)", (tid, eid, "open", ts, None))
    con.close()
    return ticket_out(query(TICKET_SQL + " WHERE t.id = ?", (tid,))[0])


@app.post("/api/events/{eid}/reject")
def reject(eid: str, body: Reject):
    ts = review(eid, "rejected", body.reviewer, body.reason, body.note)
    r = get_row(eid)
    line = {"event_id": eid, "camera_id": r["camera_id"], "onset_sec": r["onset_sec"], "clip": r["clip"],
            "reason": body.reason, "at": ts}
    with open(DB.parent / "hard_negatives.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
    return event_out(r)


@app.get("/api/tickets")
def list_tickets(status: Optional[Literal["open", "closed"]] = None):
    sql, args = TICKET_SQL, ()
    if status:
        sql, args = sql + " WHERE t.status = ?", (status,)
    return sorted((ticket_out(r) for r in query(sql, args)), key=lambda t: -t["priority"])


@app.post("/api/tickets/{tid}/close")
def close_ticket(tid: str):
    con = db()
    with con:
        n = con.execute("UPDATE tickets SET status = 'closed', closed_at = ? WHERE id = ? AND status = 'open'",
                        (now(), tid)).rowcount
    con.close()
    if not n:
        raise HTTPException(404, "open ticket not found")
    return ticket_out(query(TICKET_SQL + " WHERE t.id = ?", (tid,))[0])


@app.get("/api/hotspots")
def hotspots():
    stats = {r["camera_id"]: r for r in query(
        """SELECT e.camera_id, SUM(e.status = 'approved') AS approved_count,
                  COALESCE(SUM(t.status = 'open'), 0) AS open_tickets, MAX(e.onset_ts) AS last_event_ts
           FROM events e LEFT JOIN tickets t ON t.event_id = e.id GROUP BY e.camera_id""")}
    out = []
    for cid in dict.fromkeys([*CAMERAS, *stats]):
        c, s = cam(cid), stats.get(cid)
        out.append({"camera_id": cid, "name": c["name"], "lat": c["lat"], "lon": c["lon"],
                    "approved_count": s["approved_count"] if s else 0, "open_tickets": s["open_tickets"] if s else 0,
                    "last_event_ts": s["last_event_ts"] if s else None})
    return out


@app.get("/api/stats")
def stats():
    counts = {r["status"]: r["n"] for r in query("SELECT status, COUNT(*) AS n FROM events GROUP BY status")}
    open_n = query("SELECT COUNT(*) AS n FROM tickets WHERE status = 'open'")[0]["n"]
    gaps = [(parse(r["created_at"]) - parse(r["onset_ts"])).total_seconds() / 60
            for r in query(TICKET_SQL + " WHERE e.status = 'approved'")]
    return {"pending": counts.get("pending", 0), "approved": counts.get("approved", 0),
            "rejected": counts.get("rejected", 0), "open_tickets": open_n,
            "median_minutes_dump_to_ticket": round(statistics.median(gaps), 2) if gaps else None}


@app.get("/clips/{name}")
def clip_file(name: str):
    p = CLIPS / name
    if Path(name).name != name or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p)


if (API_DIR / "static" / "index.html").is_file():
    app.mount("/", StaticFiles(directory=API_DIR / "static", html=True), name="web")
else:
    @app.get("/", response_class=PlainTextResponse)
    def no_web():
        return "FlyTrap API is running. Build the web app (cd web && npm run build) to serve the console here."
