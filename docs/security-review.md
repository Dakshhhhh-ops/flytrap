# FlyTrap security and privacy review

Scope: `api/main.py`, `api/seed.py`, `worker/run.py`, `web/src/*`, `requirements.txt`, `web/package.json`, `.gitignore`, checked against the four product promises:

1. No unblurred frame is ever stored.
2. A human approves every ticket.
3. Every decision is in the audit log.
4. Uploads are safe.

Context that lowers some risks: the README starts uvicorn without `--host`, so it binds to 127.0.0.1. CORS allows only the Vite dev origins. All SQL is parameterised. Each finding says what changes once the API is reachable from a LAN or the internet.

**This review is from 9 December 2026 and its line numbers refer to the code of that day.** Status on 20 December:

- Fixed: C1 (only blurred or drawn events are seeded), C2 and H2 (optional worker and reviewer tokens), H3 (oversized uploads refused from the header), M1 (ffprobe check), M2, M3, M4, M5 (own temp folder, wiped at start), M6 (plain arrays, no pickle), M7 in part (Python packages are pinned to the tested versions, without hashes), L1 (`--source env:NAME`), L2 (clips and lists need the reviewer token once it is set), L3 (old clips are deleted, see [privacy.md](privacy.md)), L4 (OpenFreeMap). The size limit on uploads now covers every route that takes data.
- Improved, not solved: H1. Blurring now covers movers and missed frames, but it still has gaps, listed in [privacy.md](privacy.md).
- Open: the tokens are off unless set and the reviewer name is typed in (H2); packages and the YOLO weights are not checked against a hash (M7).

Findings are ranked by severity.

---

## CRITICAL

### C1. `api/seed.py` stores raw, unblurred demo footage
`api/seed.py:45` and `api/seed.py:58-60`

Failure scenario: the team films staged dumps, so their faces, bodies and cars are in the footage. They put the clips in `demo/` and run `python -m api.seed`. Seed posts each mp4 byte for byte to `/api/events`, and `still_of()` (line 35) cuts a JPEG from the raw frame. Unblurred clips and stills of real people end up in `clips/` and play in the review console. This breaks promise 1 in the exact flow used for the demo. The synthetic fallback has no people in it, so it is safe.

Minimal fix: run demo clips through the worker pipeline instead of posting them directly. Seed can call `worker.run.read_window` and `make_media(frames, fps, onset_idx, yolo_detector())` and post the bytes that come back. Another option is to have seed accept only clips the worker already produced, such as the files in `worker/outbox/*/clip.mp4`.

### C2. `POST /api/events` has no authentication, so anyone can store unblurred media
`api/main.py:135-151`

Failure scenario: the API cannot tell a blurred clip from an unblurred one. It trusts that only the worker calls this endpoint, but nothing enforces that. Anything that can reach the port can store any H.264 file as an event, including raw CCTV or arbitrary images. That covers a script on the LAN, or a malicious web page the reviewer has open. A `fetch(..., {mode: 'no-cors', body: FormData})` multipart POST is a CORS "simple request" with no preflight, so CORS does not stop it. Those files are then served to every reviewer. This breaks promise 1 and promise 4.

Minimal fix: add a shared worker token. The API reads `FLYTRAP_WORKER_TOKEN` from the environment and refuses to start if it is unset or empty. `create_event` takes `authorization: str = Header("")` and returns 401 unless the header equals `Bearer <token>`, compared with `hmac.compare_digest`. The worker sends the same header from `os.environ["FLYTRAP_WORKER_TOKEN"]` in `post_event` (`worker/run.py:127`). Seed sets the header on its TestClient.

---

## HIGH

### H1. The blur depends on detector recall: missed people are stored unblurred
`worker/run.py:42` and `worker/run.py:82`

Failure scenario: YOLO11n runs at `conf=0.25` on each frame independently. A person who is small, far away, occluded, partly out of frame or in low light is missed in some frames. That person shows up sharp in those frames of the stored clip, often as a visible flicker. A face behind a windscreen whose car is not detected is also exposed. Nothing checks the blur after it is applied. This is the most likely way promise 1 fails in real use.

Minimal fix (cheap, no new model):
- (a) Lower `conf` for blurring to about 0.10. An extra blur costs nothing.
- (b) Smooth over time: blur the union of boxes from frames i-k..i+k, with k about fps/2, so a one-frame miss is still covered.
- (c) Make the safe output the default: blur the whole frame outside the camera `zone`, or downscale the clip to about 480p before encoding.

Record the detector's recall on people in the data statement. Do not describe the blur as a guarantee.

### H2. The approve, reject and close endpoints have no authentication, and the reviewer name is free text
`api/main.py:187-226` and `web/src/App.tsx:16`

Failure scenario: anyone who can reach the API can approve every pending event with `curl` and create tickets without a real human review. The `reviewer` field is whatever the caller types (it lives in localStorage), so the audit log can be forged as "Alice approved". This weakens promise 2 and promise 3. It is acceptable for a demo on localhost only, which is the README's default bind. It is not acceptable once the API is exposed with `--host 0.0.0.0`, a tunnel or a deployment.

Minimal fix: use a reviewer token from an environment variable. Add one dependency:

```python
def reviewer_auth(authorization: str = Header("")):
    tok = os.environ.get("FLYTRAP_REVIEWER_TOKEN", "")
    if not tok or not hmac.compare_digest(authorization, f"Bearer {tok}"):
        raise HTTPException(401, "reviewer token required")
```

Attach it with `dependencies=[Depends(reviewer_auth)]` on `approve`, `reject` and `close_ticket`. Reading the token inside the function keeps tests easy to set up. The web `ReviewerForm` asks for the token next to the name, stores it in `sessionStorage`, and `req()` (`web/src/api.ts:54`) sends it as `Authorization`. For real accountability, map each token to a reviewer name on the server (`FLYTRAP_REVIEWERS="alice:tok1,bob:tok2"`) and write that name into the audit log instead of the client-supplied one.

### H3. Upload size is only checked after the whole body has reached disk
`api/main.py:121-126`

Failure scenario: Starlette's multipart parser spools each file part to a temporary file before the handler runs. Only then does `f.file.read(limit + 1)` apply the 50 MB and 5 MB limits. A 20 GB POST is written in full to the server's temp folder first, so the disk fills (DoS). The limit is enforced after the upload, not during it. Separately, each request holds up to 55 MB in memory.

Minimal fix:
- Add a small middleware that rejects `/api/events` requests whose `Content-Length` is missing or greater than `MAX_CLIP + MAX_STILL + 64 KiB`, with 411 or 413. Chunked uploads have no `Content-Length`, so they are refused.
- In production, also set `client_max_body_size 60m` on the reverse proxy.
- Copy the upload with `shutil.copyfileobj` and a running byte count instead of reading it into one bytes object.

---

## MEDIUM

### M1. Upload validation is shallow: client-sent content type plus a 4-byte magic check
`api/main.py:122` and `api/main.py:141-142`

Failure scenario: `f.content_type` comes from the client, so it proves nothing. The clip check `b[4:8] == b"ftyp"` accepts any ISO-BMFF file (HEIC, 3GP, MOV, a truncated file) or `ftyp` followed by any payload. A malformed or hostile "mp4" is then parsed by every reviewer's browser decoder. The JPEG check is equally thin. Both files are served with a fixed `.mp4` or `.jpg` extension and a matching MIME type, and are never interpreted as HTML, so this is not XSS. The risk is decoder bugs and junk data.

Minimal fix: after saving, run `ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height,duration -of json <file>` with a 10 s timeout. Accept only `codec_name == "h264"` with a duration under 60 s and sane dimensions, and delete the file otherwise. For the still, check that `cv2.imdecode` returns a frame. Add `X-Content-Type-Options: nosniff` to `/clips` responses.

### M2. A rejected upload leaves an orphan clip on disk
`api/main.py:141-142`

Failure scenario: the clip is written first. If the still then fails validation (415 or 413), the clip stays in `clips/` with no event row. Nobody reviews it, nothing deletes it, and it may contain people.

Minimal fix: validate both uploads before writing either one, or wrap the still in `try/except` and unlink the clip on failure.

### M3. A race lets two decisions land on one event
`api/main.py:174-184`

Failure scenario: `review()` reads the status in one connection and updates it in another. Two clicks or two reviewers at the same moment both pass the `pending` check. That gives two audit rows and two tickets, or an approve plus a reject for the same event.

Minimal fix: make the state change atomic.

```python
n = con.execute("UPDATE events SET status=?, reviewed_at=? WHERE id=? AND status='pending'", ...).rowcount
```

Raise 409 when `n == 0`, and write the audit row and the ticket in the same `with con:` transaction.

### M4. Closing a ticket is not audited
`api/main.py:217-226`

Failure scenario: closing a ticket is a decision, but it records no one and writes no `audit_log` row. Promise 3 ("every decision") is not met for closures.

Minimal fix: in the same transaction, `INSERT INTO audit_log (who, what, event_id, at)` with `what='ticket_closed'`. Require a `reviewer` in the body, or take the name from the H2 token.

### M5. Raw RTSP frames are written to the system temp folder
`worker/run.py:200-210`

Failure scenario: every 10 s, a 40 s window of unblurred frames is written as an mp4 under `%TEMP%`. The `finally: os.remove` covers Python exceptions. It does not cover:
- (a) a kill, crash, power loss or Ctrl+C twice, which leaves the file behind;
- (b) Windows, where `os.remove` raises `PermissionError` if the predictor's `VideoCapture` still holds the file. The file stays, and the new error hides the original one;
- (c) `%TEMP%` under a OneDrive-synced profile, or a backup tool, copying the file before it is deleted.

Each case stores raw footage of the public, which breaks promise 1 at the moment of failure.

Minimal fix:
- Write to a dedicated folder outside OneDrive, for example `FLYTRAP_TMP`, default `C:/dev/flytrap-tmp`.
- Delete every leftover `*.mp4` in that folder when the worker starts.
- Wrap the remove in a retry, using `Path(tmp).unlink(missing_ok=True)` in a short loop.

A better fix is to add `predict_frames(frames, fps)` to the predictor so raw frames never touch disk. File mode reads the user's own input and writes only blurred bytes. Its ffmpeg temp file at `worker/run.py:67` holds blurred frames and is always removed.

### M6. Loading model weights with pickle executes code
`ml/flytrap_model.py:144`

Failure scenario: `pickle.load` on a weights file passed with `--weights` runs any code embedded in that file. A shared or downloaded `.pkl` becomes code execution on the worker, which has the camera credentials.

Minimal fix: keep the comment and load only weights you trained yourself. Record a SHA-256 of the released weights file and check it before loading, or save the sklearn parameters with `skops` or as JSON.

### M7. Dependencies are not pinned
`requirements.txt:1-15`; `web/package.json` uses caret ranges

Failure scenario: `pip install -r requirements.txt` installs whatever version is newest. `ultralytics` was hit by a supply-chain compromise in December 2024: releases 8.3.41 and 8.3.42 shipped a cryptominer. An unpinned install on demo day can pull in a compromised or breaking release. `YOLO("yolo11n.pt")` also downloads weights at runtime with no hash check.

Minimal fix: `pip freeze > requirements.lock`, or pin with `==`, and install with `--require-hashes` if possible. Commit `web/package-lock.json` (it exists) and use `npm ci`. Vendor `yolo11n.pt` outside the repo with a known SHA-256.

---

## LOW

### L1. RTSP credentials appear on the command line
`worker/run.py:229` and `worker/run.py:240`

`--source rtsp://user:pass@host/...` is visible in the process list and shell history, and in the README example once someone fills in real credentials. The worker's own `print` calls never print the URL, which is good. OpenCV and FFmpeg can still echo it in error output.

Minimal fix: allow `--source env:FLYTRAP_RTSP_URL`, or fall back to `os.environ["FLYTRAP_RTSP_URL"]`. Never print `args.source`.

### L2. Media and the event list are public to anyone who can reach the API
`api/main.py:154-171` and `api/main.py:255-260`

`/api/events` lists every event, including rejected ones, and `/clips/{name}` serves each file with no authentication. File names are uuid4, but the list endpoint reveals them.

Minimal fix: once H2 is in place, apply `reviewer_auth` to the GET endpoints and `/clips` as well. Videos and images load through `<video src>`, which cannot send headers, so use a cookie or a short-lived signed query parameter.

### L3. No retention or deletion policy
`api/main.py:131`, `api/main.py:204` and `worker/run.py:134-138`

Clips of rejected events, the outbox and `hard_negatives.jsonl` are kept forever. They are blurred, but they still show public places with timestamps.

Minimal fix: document a retention period. Add a cleanup step that deletes the clip and still of rejected events after N days and closed tickets after M days.

### L4. Map tiles come from the public OSM server
`web/src/MapView.tsx:9`

Each map view sends the reviewer's IP address and the viewed area to tile.openstreetmap.org. OSM's tile usage policy also discourages heavy production use.

Minimal fix: this is acceptable for a demo. Use a self-hosted or contracted tile server for a deployment.

---

## Checked and fine

- **SQL injection:** every query uses `?` placeholders, and the `status` filters are `Literal` enums (`api/main.py:155`, `api/main.py:210`). There is no string-built SQL that takes user input.
- **Clip path traversal:** FastAPI's `{name}` never matches `/`. The check `Path(name).name != name` rejects `..\x`, `C:x` and similar names on Windows. `..` resolves to a directory, so `is_file()` returns false and the request gets a 404 (`api/main.py:257-258`). Stored names come from `uuid4().hex` and a fixed extension, and the client file name is never used (`api/main.py:129`).
- **CORS:** only `http://localhost:5173` and `http://127.0.0.1:5173` are allowed, with no credentials. The approve and reject endpoints need a JSON body, which forces a preflight, so they cannot be triggered from another site. The no-body close endpoint and multipart create endpoint can be (see C2 and H2).
- **XSS:** there is no `dangerouslySetInnerHTML`. React escapes every camera name and other text. The two MapLibre `setHTML` popups (`web/src/MapView.tsx:61` and `web/src/MapView.tsx:69-72`) pass every string through `esc()`, and the only values left unescaped are numbers from the API.
- **Secrets in the repo:** none found. `.env`, `*.db`, `clips/`, `*.mp4`, `worker/outbox/` and `hard_negatives.jsonl` are gitignored.
- **Worker outbox:** stores only blurred media (`worker/run.py:134-138`).
- **Encode temp file:** holds blurred frames only and is removed in `finally` (`worker/run.py:67-77`).
