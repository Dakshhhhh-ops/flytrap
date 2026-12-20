import asyncio
import contextlib
import csv
import hashlib
import hmac
import io
import json
import logging
import os
import shutil
import sqlite3
import statistics
import subprocess
import threading
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import Cookie, Depends, FastAPI, File, Form, Header, HTTPException, Path as ApiPath, Request, Response, UploadFile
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
SMALL_BODY = 64 * 1024  # JSON bodies, and the form fields and multipart overhead of an upload
MAX_BODY = MAX_CLIP + MAX_STILL + SMALL_BODY
KEEP_DAYS = float(os.environ.get("FLYTRAP_KEEP_DAYS", 30))  # 0 = keep every clip
SILENT_AFTER = timedelta(minutes=5)  # a live worker reports every 10 to 40 s
log = logging.getLogger("flytrap")
SIZE_WEIGHT = {"small": 1, "medium": 2, "large": 3}
HEAD_START = 2  # hours added to every age, so that size already counts for a dump that just happened
# where each kind of waste should go; what really happened is recorded as recovered_kg when the ticket is closed
DESTINATION = {"mattress": "recycle", "e-waste": "recycle", "cardboard": "recycle", "paper": "recycle", "wood": "recycle",
               "construction": "recycle", "furniture": "reuse", "mixed": "landfill",
               "tyre": "recycle", "container": "recycle", "cups": "landfill"}
KEEP_DRY = {"mattress", "cardboard", "paper", "wood"}  # recyclable only while dry, so these go first
HOLDS_WATER = {"tyre", "container", "cups", "furniture"}  # standing water where Aedes (dengue) mosquitoes breed
DRY_WEIGHT = 2  # a choice, not fitted: a dry mattress outranks a same-size pile of twice its age
REPEAT_DAYS = 90  # a dump this soon after another at the same spot counts as a repeat
WasteType = Literal["mattress", "e-waste", "cardboard", "paper", "wood", "construction", "furniture", "mixed",
                    "tyre", "container", "cups"]
CAMERAS = {c["camera_id"]: c for c in json.loads((API_DIR / "cameras.json").read_text())}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, camera_id TEXT, onset_ts TEXT, onset_sec REAL,
  dump_type TEXT, confidence REAL, bbox TEXT, size_estimate TEXT, source TEXT, model TEXT,
  clip TEXT, still TEXT, status TEXT, created_at TEXT, reviewed_at TEXT);
CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, event_id TEXT, status TEXT, created_at TEXT, closed_at TEXT,
  waste_type TEXT, after_photo TEXT, weight_kg REAL, recovered_kg REAL, open311 TEXT, open311_id TEXT);
CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, who TEXT, what TEXT, event_id TEXT,
  reason TEXT, note TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS cameras (camera_id TEXT PRIMARY KEY, seen_at TEXT);
"""


class Meta(BaseModel):
    event_id: Optional[str] = Field(default=None, pattern="^[0-9a-f]{32}$")  # chosen by the worker, same on every retry
    camera_id: str = Field(min_length=1, max_length=64)
    onset_ts: datetime
    onset_sec: float = Field(ge=0)
    dump_type: Literal["static", "dynamic", "unknown"]
    confidence: float = Field(ge=0, le=1)
    bbox: Optional[list[float]] = Field(default=None, min_length=4, max_length=4)
    size_estimate: Literal["small", "medium", "large"]
    source: Literal["file", "rtsp", "manual"]
    model: str = Field(max_length=64)


class Approve(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=2000)


class ApproveSized(Approve):
    size: Optional[Literal["small", "medium", "large"]] = None  # the reviewer's correction of the automatic estimate
    waste_type: WasteType = "mixed"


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
    have = {r["name"] for r in con.execute("PRAGMA table_info(tickets)")}
    for col in ("waste_type TEXT", "after_photo TEXT", "weight_kg REAL", "recovered_kg REAL", "open311 TEXT", "open311_id TEXT"):
        if col.split()[0] not in have:  # database made before cleanups were recorded
            con.execute(f"ALTER TABLE tickets ADD COLUMN {col}")
    return con


def query(sql: str, args=()) -> list[sqlite3.Row]:
    con = db()
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def cam(camera_id: str) -> dict:
    return CAMERAS.get(camera_id, {"name": camera_id, "lat": None, "lon": None})


def media_url(name: Optional[str]) -> Optional[str]:
    return f"/clips/{name}" if name else None  # None: deleted by purge()


def event_out(r: sqlite3.Row) -> dict:
    c = cam(r["camera_id"])
    return {"id": r["id"], "camera_id": r["camera_id"], "camera_name": c["name"], "lat": c["lat"], "lon": c["lon"],
            "onset_ts": r["onset_ts"], "dump_type": r["dump_type"], "confidence": r["confidence"],
            "size_estimate": r["size_estimate"], "source": r["source"], "status": r["status"], "clip_url": media_url(r["clip"]),
            "still_url": media_url(r["still"]), "created_at": r["created_at"], "reviewed_at": r["reviewed_at"]}


def ticket_out(r: sqlite3.Row) -> dict:
    c = cam(r["camera_id"])
    # age counts from the dump itself: waste that has sat longer is picked up first
    end = parse(r["closed_at"]) if r["closed_at"] else datetime.now(timezone.utc)
    age_hours = max(0.0, (end - parse(r["onset_ts"])).total_seconds() / 3600)
    waste = r["waste_type"] or "mixed"
    clean_until = r["next_dump"] or now()
    return {"id": r["id"], "event_id": r["event_id"], "camera_id": r["camera_id"], "camera_name": c["name"],
            "lat": c["lat"], "lon": c["lon"], "size_estimate": r["size_estimate"], "still_url": media_url(r["still"]), "status": r["status"],
            "onset_ts": r["onset_ts"], "created_at": r["created_at"], "closed_at": r["closed_at"],
            "waste_type": waste, "destination": DESTINATION[waste], "keep_dry": waste in KEEP_DRY,
            "holds_water": waste in HOLDS_WATER, "open311": r["open311"], "open311_id": r["open311_id"],
            "earlier_dumps": r["earlier_dumps"], "dumped_again": bool(r["closed_at"] and r["next_dump"]),
            "clean_days": round((parse(clean_until) - end).total_seconds() / 86400, 2) if r["closed_at"] else None,
            "after_url": media_url(r["after_photo"]),
            "weight_kg": r["weight_kg"], "recovered_kg": r["recovered_kg"],
            "priority": round((age_hours + HEAD_START) * SIZE_WEIGHT[r["size_estimate"]]
                              * (DRY_WEIGHT if waste in KEEP_DRY else 1), 3)}


# the other approved dumps at the same spot: how many came shortly before, and the first one after the cleanup
TICKET_SQL = f"""SELECT t.*, e.camera_id, e.size_estimate, e.still, e.onset_ts,
                  (SELECT COUNT(*) FROM events b WHERE b.camera_id = e.camera_id AND b.status = 'approved'
                   AND b.onset_ts < e.onset_ts AND julianday(b.onset_ts) >= julianday(e.onset_ts) - {REPEAT_DAYS}) AS earlier_dumps,
                  (SELECT MIN(a.onset_ts) FROM events a WHERE a.camera_id = e.camera_id AND a.status = 'approved'
                   AND a.onset_ts > t.closed_at) AS next_dump
                FROM tickets t JOIN events e ON e.id = t.event_id"""

_warned = set()


def require_token(env: str):
    """Dependency: `Authorization: Bearer $<env>`. Unset env var = local dev, allowed with one warning."""
    def check(authorization: str = Header("")):
        tok = os.environ.get(env, "")
        if not tok:
            if env not in _warned:
                _warned.add(env)
                log.warning("%s is not set: endpoint is open (local dev only)", env)
            return
        if not hmac.compare_digest(authorization.encode(), f"Bearer {tok}".encode()):
            raise HTTPException(401, "missing or wrong token")
    return Depends(check)


worker_auth, reviewer_auth = require_token("FLYTRAP_WORKER_TOKEN"), require_token("FLYTRAP_REVIEWER_TOKEN")


def media_key() -> str:
    """What the browser shows to load clips: derived from the reviewer token, so the cookie never holds the token."""
    return hmac.new(os.environ.get("FLYTRAP_REVIEWER_TOKEN", "").encode(), b"media", hashlib.sha256).hexdigest()


def media_auth(flytrap_media: str = Cookie(""), authorization: str = Header("")):
    """<video> and <img> cannot send a header, so clips also accept the cookie from /api/login."""
    tok = os.environ.get("FLYTRAP_REVIEWER_TOKEN", "")
    if tok and not (hmac.compare_digest(flytrap_media.encode(), media_key().encode())
                    or hmac.compare_digest(authorization.encode(), f"Bearer {tok}".encode())):
        raise HTTPException(401, "missing or wrong token")


class BodyLimit:
    """Refuse oversized bodies from the Content-Length header, before the multipart parser spools them: the parser
    runs before the token check. The server (h11/httptools) rejects a body longer than its Content-Length."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            path = scope["path"]
            limit = MAX_BODY if path == "/api/events" else MAX_STILL + SMALL_BODY if path.endswith("/close") else SMALL_BODY
            cl = dict(scope["headers"]).get(b"content-length")
            if cl is None or not cl.isdigit() or int(cl) > limit:
                code = 411 if cl is None else 413
                return await PlainTextResponse("upload too large or without Content-Length", code)(scope, receive, send)
        await self.app(scope, receive, send)


def purge() -> int:
    """Delete media nobody needs any more: KEEP_DAYS after a rejection the clip and still, after a cleanup the clip.
    The rows, the audit log and the before and after photos of a cleanup stay."""
    if KEEP_DAYS <= 0:
        return 0
    old = iso(datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS))
    gone, con = 0, db()
    try:
        rows = con.execute("""SELECT e.id, e.status, e.clip, e.still FROM events e LEFT JOIN tickets t ON t.event_id = e.id
                              WHERE e.clip IS NOT NULL AND ((e.status = 'rejected' AND e.reviewed_at < ?)
                                                            OR (t.status = 'closed' AND t.closed_at < ?))""", (old, old)).fetchall()
        for r in rows:
            keep = r["still"] if r["status"] == "approved" else None
            names = [r["clip"]] if keep else [r["clip"], r["still"]]
            try:
                with con:  # the row forgets its files only once they are gone, so a failure here is tried again next time
                    # only if nobody undid the decision meanwhile
                    if con.execute("UPDATE events SET clip = NULL, still = ? WHERE id = ? AND status = ?", (keep, r["id"], r["status"])).rowcount:
                        for name in names:
                            (CLIPS / name).unlink(missing_ok=True)
                        gone += len(names)
            except OSError as e:  # Windows: a clip that is being played cannot be deleted
                log.warning("could not delete old media of event %s: %s", r["id"], e)
    finally:
        con.close()
    return gone


@contextlib.asynccontextmanager
async def lifespan(_):
    async def daily():
        while True:
            try:
                n = await asyncio.to_thread(purge)
                if n:
                    log.warning("deleted %d media files older than %g days", n, KEEP_DAYS)
            except Exception:
                log.exception("deleting old media failed; trying again tomorrow")
            await asyncio.sleep(86400)
    task = asyncio.create_task(daily())
    yield
    task.cancel()


app = FastAPI(title="FlyTrap", lifespan=lifespan)
app.add_middleware(BodyLimit)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    query("SELECT 1")  # a 500 here means the database cannot be opened
    return {"ok": True}


@app.post("/api/login", dependencies=[reviewer_auth])
def login(request: Request, response: Response):
    response.set_cookie("flytrap_media", media_key(), path="/clips", httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")
    return {"ok": True}


def read_upload(f: UploadFile, ctype: str, magic_ok, limit: int) -> bytes:
    if f.content_type != ctype:
        raise HTTPException(415, f"upload must be {ctype}")
    data = f.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"file larger than {limit} bytes")
    if not magic_ok(data):
        raise HTTPException(415, f"content is not {ctype}")
    return data


def probe_ok(path: Path, codec: str) -> bool:
    """ffprobe says the file's first video stream is `codec` (h264 clip under 60 s, or mjpeg still)."""
    if not shutil.which("ffprobe"):
        if "ffprobe" not in _warned:
            _warned.add("ffprobe")
            log.warning("ffprobe not on PATH: uploads get only the magic-byte check")
        return True
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name,width,height:format=duration", "-of", "json", str(path)],
                           capture_output=True, timeout=10)
        info = json.loads(r.stdout or b"{}")
        st = info["streams"][0]
    except (subprocess.TimeoutExpired, ValueError, KeyError, IndexError):
        return False
    dur = float(info.get("format", {}).get("duration") or 0)
    return st.get("codec_name") == codec and 0 < st.get("width", 0) <= 4096 and 0 < st.get("height", 0) <= 4096 \
        and (codec != "h264" or 0 < dur <= 60)


def save_uploads(items: list[tuple[bytes, str, str]]) -> list[str]:
    """Write (data, ext, codec) files, ffprobe each; on any failure delete all of them and 415."""
    CLIPS.mkdir(parents=True, exist_ok=True)
    names = []
    try:
        for data, ext, codec in items:
            name = f"{uuid.uuid4().hex}.{ext}"  # never use the client filename
            names.append(name)
            (CLIPS / name).write_bytes(data)
            if not probe_ok(CLIPS / name, codec):
                raise HTTPException(415, f"{ext} upload is not a valid {codec} file")
        return names
    except BaseException:
        for n in names:
            (CLIPS / n).unlink(missing_ok=True)
        raise


@app.post("/api/events", dependencies=[worker_auth])
def create_event(meta: str = Form(...), clip: UploadFile = File(...), still: UploadFile = File(...)):
    try:
        m = Meta.model_validate_json(meta)
    except ValidationError as e:
        raise HTTPException(422, json.loads(e.json()))
    if m.event_id and query("SELECT 1 FROM events WHERE id = ?", (m.event_id,)):
        return {"id": m.event_id}  # a retry of an event we already have
    clip_b = read_upload(clip, "video/mp4", lambda b: b[4:8] == b"ftyp", MAX_CLIP)
    still_b = read_upload(still, "image/jpeg", lambda b: b[:3] == b"\xff\xd8\xff", MAX_STILL)
    clip_name, still_name = save_uploads([(clip_b, "mp4", "h264"), (still_b, "jpg", "mjpeg")])
    eid = m.event_id or uuid.uuid4().hex
    con = db()
    with con:
        new = con.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, m.camera_id, iso(m.onset_ts), m.onset_sec, m.dump_type, m.confidence,
                     json.dumps(m.bbox), m.size_estimate, m.source, m.model, clip_name, still_name,
                     "pending", now(), None)).rowcount
    con.close()
    if not new:  # the same event arrived twice at once
        for n in (clip_name, still_name):
            (CLIPS / n).unlink(missing_ok=True)
    return {"id": eid}


@app.get("/api/events", dependencies=[reviewer_auth])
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


@app.get("/api/events/{eid}", dependencies=[reviewer_auth])
def get_event(eid: str):
    return event_out(get_row(eid))


def review(eid: str, status: str, who: str, reason: Optional[str], note: str, ticket: Optional[str] = None,
           size: Optional[str] = None, waste_type: Optional[str] = None) -> str:
    """Atomic: only a still-pending event changes; status, audit row and ticket commit together."""
    was = get_row(eid)["size_estimate"]  # 404 if unknown
    if size and size != was:
        note = f"{note} [size {was} -> {size}]".strip()
    ts = now()
    con = db()
    try:
        with con:
            n = con.execute("UPDATE events SET status = ?, reviewed_at = ?, size_estimate = COALESCE(?, size_estimate) "
                            "WHERE id = ? AND status = 'pending'", (status, ts, size, eid)).rowcount
            if not n:
                raise HTTPException(409, "event already reviewed")
            con.execute("INSERT INTO audit_log (who, what, event_id, reason, note, at) VALUES (?,?,?,?,?,?)",
                        (who, status, eid, reason, note, ts))
            if ticket:
                con.execute("INSERT INTO tickets (id, event_id, status, created_at, waste_type) VALUES (?,?,?,?,?)",
                            (ticket, eid, "open", ts, waste_type))
    finally:
        con.close()
    return ts


_negatives = threading.Lock()  # held over the decision and its line in hard_negatives.jsonl, so that the two agree


def public_still(name: Optional[str]) -> Optional[str]:
    """Absolute link to the blurred still for other systems; needs FLYTRAP_PUBLIC_URL. Clips and after photos stay private."""
    base = os.environ.get("FLYTRAP_PUBLIC_URL", "")
    return f"{base.rstrip('/')}/open311/v2/media/{name}" if base and name else None


def send_open311(t: dict, still: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """POST a new ticket to the city's Open311 GeoReport v2 server: ("sent", id), ("not sent", None), or (None, None) when
    not configured. Never raises: the ticket already exists and must stay."""
    url, key = os.environ.get("OPEN311_URL"), os.environ.get("OPEN311_API_KEY")
    if not url or not key:
        return None, None
    form = {"api_key": key, "service_code": os.environ.get("OPEN311_SERVICE_CODE", "illegal_dumping"), "lat": t["lat"], "long": t["lon"],
            "description": f"Illegal dumping: {t['size_estimate']} pile of {t['waste_type']} waste at {t['camera_name']}, "
                           f"seen {t['onset_ts']}. FlyTrap ticket {t['id']}"}
    if link := public_still(still):
        form["media_url"] = link
    try:
        if t["lat"] is None:
            raise ValueError("no coordinates")
        # shortcut: one try inside the approval request, 5 s; add a retry queue if the city's server is often down
        req = urllib.request.Request(url.rstrip("/") + "/requests.json", urllib.parse.urlencode(form).encode())
        with urllib.request.urlopen(req, timeout=5) as r:
            first = json.loads(r.read(1 << 20))[0]
        return "sent", str(first.get("service_request_id") or first["token"])
    except Exception as e:  # any answer that is not an id counts as not sent
        log.warning("Open311: ticket %s not sent: %s", t["id"], type(e).__name__)
        return "not sent", None


@app.post("/api/events/{eid}/approve", dependencies=[reviewer_auth])
def approve(eid: str, body: ApproveSized):
    tid = uuid.uuid4().hex
    review(eid, "approved", body.reviewer, None, body.note, ticket=tid, size=body.size, waste_type=body.waste_type)
    row = query(TICKET_SQL + " WHERE t.id = ?", (tid,))[0]
    t = ticket_out(row)
    t["open311"], t["open311_id"] = send_open311(t, row["still"])
    if t["open311"]:
        con = db()
        try:
            with con:
                con.execute("UPDATE tickets SET open311 = ?, open311_id = ? WHERE id = ?", (t["open311"], t["open311_id"], tid))
        finally:
            con.close()
    return t


@app.get("/open311/v2/requests.json", dependencies=[reviewer_auth])
def open311_requests(status: Optional[Literal["open", "closed"]] = None):
    """FlyTrap tickets in the Open311 GeoReport v2 format. Read-only."""
    rows = query(TICKET_SQL + (" WHERE t.status = ?" if status else "") + " ORDER BY t.created_at DESC", (status,) if status else ())
    return [{"service_request_id": t["id"], "status": t["status"], "service_name": "Illegal dumping", "service_code": "illegal_dumping",
             "description": f"{t['size_estimate']} pile of {t['waste_type']} waste at {t['camera_name']}",
             "requested_datetime": t["created_at"], "updated_datetime": t["closed_at"] or t["created_at"],
             "lat": t["lat"], "long": t["lon"], "media_url": public_still(r["still"])} for r in rows for t in [ticket_out(r)]]


@app.get("/open311/v2/media/{name}")
def open311_media(name: str):
    """The blurred still of an approved dump, without a login: the city's server cannot send our token. Off by default."""
    if not os.environ.get("FLYTRAP_PUBLIC_URL") or not query("SELECT 1 FROM events WHERE still = ? AND status = 'approved'", (name,)):
        raise HTTPException(404, "not found")
    return clip_file(name)


@app.post("/api/events/{eid}/reject", dependencies=[reviewer_auth])
def reject(eid: str, body: Reject):
    with _negatives:
        ts = review(eid, "rejected", body.reviewer, body.reason, body.note)
        r = get_row(eid)
        line = {"event_id": eid, "camera_id": r["camera_id"], "onset_sec": r["onset_sec"], "clip": r["clip"],
                "reason": body.reason, "at": ts}
        with open(DB.parent / "hard_negatives.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    return event_out(r)


@app.post("/api/events/{eid}/undo", dependencies=[reviewer_auth])
def undo(eid: str, body: Approve):
    """Put a decision made by mistake back in the queue. Not once the pile is cleaned up or the clip is deleted.
    A size the reviewer corrected stays corrected."""
    was, con = get_row(eid)["status"], db()
    f = DB.parent / "hard_negatives.jsonl"
    try:
        with _negatives, con:
            n = con.execute("UPDATE events SET status = 'pending', reviewed_at = NULL WHERE id = ? AND status = ? "
                            "AND status != 'pending' AND clip IS NOT NULL AND NOT EXISTS "
                            "(SELECT 1 FROM tickets WHERE event_id = events.id AND status = 'closed')", (eid, was)).rowcount
            if not n:
                raise HTTPException(409, "nothing to undo, or too late")
            con.execute("DELETE FROM tickets WHERE event_id = ?", (eid,))
            con.execute("INSERT INTO audit_log (who, what, event_id, reason, note, at) VALUES (?,'undone',?,?,?,?)",
                        (body.reviewer, eid, f"was {was}", body.note, now()))
            if was == "rejected" and f.exists():  # if this fails, the undo is rolled back too
                kept = [x for x in f.read_text(encoding="utf-8").splitlines() if f'"event_id": "{eid}"' not in x]
                tmp = f.with_suffix(".tmp")
                tmp.write_text("".join(x + "\n" for x in kept), encoding="utf-8")
                os.replace(tmp, f)
    finally:
        con.close()
    return event_out(get_row(eid))


@app.get("/api/tickets", dependencies=[reviewer_auth])
def list_tickets(status: Optional[Literal["open", "closed"]] = None):
    sql, args = TICKET_SQL, ()
    if status:
        sql, args = sql + " WHERE t.status = ?", (status,)
    return sorted((ticket_out(r) for r in query(sql, args)), key=lambda t: -t["priority"])


CSV_COLUMNS = ["id", "status", "camera_name", "lat", "lon", "waste_type", "destination", "size_estimate", "onset_ts", "created_at",
               "approved_by", "closed_at", "closed_by", "weight_kg", "recovered_kg", "earlier_dumps", "dumped_again", "clean_days"]


@app.get("/api/tickets.csv", dependencies=[reviewer_auth])
def tickets_csv():
    """Every ticket as a spreadsheet, for the city's own work-order system or report."""
    who = {(r["event_id"], r["what"]): r["who"] for r in query("SELECT event_id, what, who FROM audit_log ORDER BY id")}
    out = io.StringIO()
    w = csv.DictWriter(out, CSV_COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in query(TICKET_SQL + " ORDER BY t.created_at"):
        t = ticket_out(r)
        t |= {"approved_by": who.get((t["event_id"], "approved")), "closed_by": who.get((t["event_id"], "ticket_closed"))}
        # a typed name such as "=cmd()" must stay text when the file is opened in Excel
        w.writerow({k: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" and v else v for k, v in t.items()})
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",  # BOM: Excel reads it as UTF-8
                    headers={"Content-Disposition": 'attachment; filename="flytrap-tickets.csv"'})


@app.post("/api/tickets/{tid}/close", dependencies=[reviewer_auth])
def close_ticket(tid: str, after: UploadFile = File(...), weight_kg: float = Form(gt=0, le=20000),
                 recovered_kg: float = Form(ge=0), reviewer: str = Form(min_length=1, max_length=100),
                 note: str = Form("", max_length=2000)):
    """Needs proof: a photo of the cleaned spot, the weight removed, and how much of it was recycled or reused."""
    if recovered_kg > weight_kg:
        raise HTTPException(422, "recovered_kg cannot be more than weight_kg")
    if not query("SELECT 1 FROM tickets WHERE id = ? AND status = 'open'", (tid,)):
        raise HTTPException(404, "open ticket not found")
    photo = read_upload(after, "image/jpeg", lambda b: b[:3] == b"\xff\xd8\xff", MAX_STILL)
    name, = save_uploads([(photo, "jpg", "mjpeg")])
    ts, n, con = now(), 0, db()
    try:
        with con:
            n = con.execute("UPDATE tickets SET status = 'closed', closed_at = ?, after_photo = ?, weight_kg = ?, "
                            "recovered_kg = ? WHERE id = ? AND status = 'open'",
                            (ts, name, weight_kg, recovered_kg, tid)).rowcount
            if n:
                con.execute("INSERT INTO audit_log (who, what, event_id, reason, note, at) "
                            "SELECT ?, 'ticket_closed', event_id, id, ?, ? FROM tickets WHERE id = ?",
                            (reviewer, f"{note} [{weight_kg:g} kg, {recovered_kg:g} kg recovered]".strip(), ts, tid))
    finally:
        con.close()
        if not n:
            (CLIPS / name).unlink(missing_ok=True)
    if not n:
        raise HTTPException(404, "open ticket not found")  # someone else closed it meanwhile
    return ticket_out(query(TICKET_SQL + " WHERE t.id = ?", (tid,))[0])


@app.post("/api/cameras/{camera_id}/heartbeat", dependencies=[worker_auth])
def heartbeat(camera_id: str = ApiPath(max_length=64)):
    """Sent by a live worker after each window it has checked, so a dead camera or worker shows in the console."""
    con = db()
    with con:
        con.execute("INSERT OR REPLACE INTO cameras VALUES (?, ?)", (camera_id, now()))
    con.close()
    return {"ok": True}


def silent_cameras() -> list[dict]:
    """Cameras that were being watched and no longer are. Taking one out of cameras.json retires it."""
    limit = iso(datetime.now(timezone.utc) - SILENT_AFTER)
    return [{"camera_id": r["camera_id"], "name": cam(r["camera_id"])["name"], "last_seen_ts": r["seen_at"]}
            for r in query("SELECT * FROM cameras WHERE seen_at < ? ORDER BY seen_at", (limit,)) if r["camera_id"] in CAMERAS]


@app.get("/api/hotspots", dependencies=[reviewer_auth])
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


@app.get("/api/stats", dependencies=[reviewer_auth])
def stats():
    counts = {r["status"]: r["n"] for r in query("SELECT status, COUNT(*) AS n FROM events GROUP BY status")}
    open_n = query("SELECT COUNT(*) AS n FROM tickets WHERE status = 'open'")[0]["n"]
    gaps = [(parse(r["created_at"]) - parse(r["onset_ts"])).total_seconds() / 60
            for r in query(TICKET_SQL + " WHERE e.status = 'approved'")]
    done = query(TICKET_SQL + " WHERE t.status = 'closed'")
    clean = [(parse(r["closed_at"]) - parse(r["onset_ts"])).total_seconds() / 3600 for r in done]
    return {"pending": counts.get("pending", 0), "approved": counts.get("approved", 0),
            "rejected": counts.get("rejected", 0), "open_tickets": open_n,
            "median_minutes_dump_to_ticket": round(statistics.median(gaps), 2) if gaps else None,
            "kg_removed": round(sum(r["weight_kg"] or 0 for r in done), 1),
            "kg_recovered": round(sum(r["recovered_kg"] or 0 for r in done), 1),
            "cleanups": len(done), "still_clean": sum(r["next_dump"] is None for r in done),
            "median_hours_dump_to_clean": round(statistics.median(clean), 2) if clean else None,
            "silent_cameras": silent_cameras()}


@app.get("/clips/{name}", dependencies=[Depends(media_auth)])
def clip_file(name: str):
    p = CLIPS / name
    if Path(name).name != name or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private"})


if (API_DIR / "static" / "index.html").is_file():
    app.mount("/", StaticFiles(directory=API_DIR / "static", html=True), name="web")
else:
    @app.get("/", response_class=PlainTextResponse)
    def no_web():
        return "FlyTrap API is running. Build the web app (cd web && npm run build) to serve the console here."
