# FlyTrap build contract

This file is the single source of truth that lets the four parts be built in parallel. Change it only by agreement.

## What FlyTrap is

Illegal dumping is filmed by CCTV, but almost nobody acts on the footage. FlyTrap takes CCTV video, detects the moment someone dumps waste, and cuts a short clip with every person and vehicle blurred. A sanitation reviewer approves or rejects it in one click. An approved clip becomes a cleanup ticket and a pin on a hotspot map. Nothing is dispatched without human approval, and no identifiable image is ever stored.

## Layout

```
ml/      training, evaluation, baselines, bench.py   (Python)
worker/  video -> detections -> blurred clip -> POST to api   (Python)
api/     FastAPI + SQLite: events, review, tickets, hotspots; serves web build + clips
web/     React + Vite + TypeScript + MapLibre review console (built into api/static)
docs/    this contract, architecture, data statement
```

- One shared Python 3.11 virtualenv **outside OneDrive**: `C:/dev/venvs/flytrap` (python: `C:/dev/venvs/flytrap/Scripts/python.exe`). It has torch with CUDA (RTX 4050, 6 GB VRAM), ultralytics, opencv, fastapi and pytest already installed by the orchestrator. If you need another package, add it to `requirements.txt` and install it with that python's `-m pip install`; never create another venv.

## Data (never committed)

- `MIVIA_ROOT` env var, default `C:/data/mivia-iwdd` (outside the repo and outside OneDrive). The user is downloading it now, so it may be incomplete. Code must work on whatever subset exists.
- Layout: `MIVIA_ROOT/train/` with 400 videos plus JSON annotations, and `MIVIA_ROOT/test/` with 100 videos plus JSON annotations. These come from the Google Drive links in https://github.com/MiviaLab/IllegalWasteDumping.
- The exact annotation format is unknown until the download finishes. Write a loader that inspects the files and adapts to them. Expected fields: a per-video label (positive or negative), the type for positives (static or dynamic), and the dump onset time `g` in seconds or frames.
- Reference repo for format and scorer: https://github.com/angadbajwa23/watch-the-act-iwdd (MIT licence). Read it. Code may be reused with attribution in a comment.
- Cite in the README: Greco, Ricciardi, Sansone, Vento, Image and Vision Computing 174 (2026) 106125; Bouwmans et al., "Illegal waste dumping detection", WACV 2026 Workshops, pp. 539–548.

## Evaluation rules (non-negotiable)

- Splits are camera-disjoint (scene-disjoint): no camera or scene appears in both train and eval. Never report a random-split number as a headline.
- Scoring follows the contest rule:
  - A positive video counts as a true positive if a prediction `p` falls within `g-3 <= p <= g+10` seconds.
  - A prediction outside that window counts as a false positive. So does any prediction on a negative video.
  - A positive video with no prediction is a false negative.
  - Report F1, precision, recall, median onset error (s), fps and peak memory.
- Baselines on the same split:
  - (a) A first-frame-only classifier (the scene-shortcut floor; watch-the-act reports F1 0.687).
  - (b) A frame-difference / background-subtraction heuristic.
- Never claim to beat the IWDD 2026 winner's 0.57. That was on a private test set.
- Every number in the README comes from `ml/bench.py` output saved to `ml/results/*.json`.

## Predictor interface (shared by ml, bench and worker)

Every detector, including the FlyTrap model and both baselines, is a class in `ml/` with this interface:

```python
class Predictor:
    name: str
    def fit(self, videos: list["Video"]) -> None: ...          # may be a no-op
    def predict(self, video_path: str) -> list[dict]: ...      # at most ONE alarm per video
    # each dict: {"onset_sec": float, "confidence": float,
    #             "bbox": [x, y, w, h] | None, "dump_type": "static|dynamic|unknown"}
```

- `Video` is the dataclass in `ml/data.py` with these fields: `path`, `camera_id`, `label` (0 or 1), `onset_sec` (float or None), `dump_type`, `fps`, `n_frames`.
- The contest scores one alarm per video. If `predict` returns several, bench uses the first.
- `ml/flytrap_model.py` exposes `load_flytrap(weights_path) -> Predictor`. The worker imports only that.

## Worker -> API event (HTTP POST /api/events, multipart)

Form fields:
- `meta`: JSON string with these fields:
  ```json
  {
    "event_id": "32 hex digits, optional; the same on every retry, so one event is stored once",
    "camera_id": "cam-01",
    "onset_ts": "2026-12-10T21:14:05Z",
    "onset_sec": 132.4,
    "dump_type": "static|dynamic|unknown",
    "confidence": 0.83,
    "bbox": [x, y, w, h],
    "size_estimate": "small|medium|large",
    "source": "file|rtsp|manual",
    "model": "flytrap-v3"
  }
  ```
- `clip`: mp4 (H.264), about 20 s: 10 s before onset to 10 s after. People and vehicles are blurred before writing.
- `still`: jpg of the pile after the dump, also blurred.

The response is `{"id": "<event_id>"}`.

## Cameras

Cameras live in `api/cameras.json`, which the API loads at startup:

```json
[{"camera_id": "cam-01", "name": "...", "lat": 40.0, "lon": -74.0, "zone": [[x,y],...]}]
```

`zone` is the no-dumping polygon in pixel coordinates. It is optional; if missing, the whole frame counts.

## API (FastAPI, SQLite file `flytrap.db`, clips stored under `clips/`)

| Method and path | Request | Response / effect |
|---|---|---|
| `GET /api/health` | | `{"ok": true}` |
| `POST /api/login` | | `{"ok": true}`; sets a cookie that lets the browser load clips |
| `POST /api/events` | as above | creates an event with status `pending` |
| `GET /api/events?status=pending\|approved\|rejected` | | list of `{id, camera_id, camera_name, lat, lon, onset_ts, dump_type, confidence, size_estimate, source, status, clip_url, still_url, created_at, reviewed_at}`; `clip_url` and `still_url` are null once the files are deleted |
| `GET /api/events/{id}` | | one event |
| `POST /api/events/{id}/approve` | `{"reviewer": "name", "note": "...", "size": "small\|medium\|large"}` (`size` optional: corrects the estimate; also optional `waste_type`: `mixed` (default), `mattress`, `furniture`, `e-waste`, `cardboard`, `paper`, `wood`, `construction`, `tyre`, `container` or `cups`) | status `approved`, creates a ticket, returns the ticket |
| `POST /api/events/{id}/reject` | `{"reviewer": "name", "reason": "not_dumping\|duplicate\|other", "note": "..."}` | status `rejected`; the event id is appended to `hard_negatives.jsonl` |
| `POST /api/events/{id}/undo` | `{"reviewer": "name", "note": "..."}` | back to `pending`; the ticket or hard-negative line is removed. 409 if the event is pending, its ticket is closed or its clip is deleted |
| `GET /api/tickets?status=open\|closed` | | list of `{id, event_id, camera_id, camera_name, lat, lon, size_estimate, waste_type, destination, still_url, after_url, weight_kg, recovered_kg, status, onset_ts, created_at, closed_at, priority, keep_dry, holds_water, open311, open311_id, earlier_dumps, dumped_again, clean_days}` |
| `POST /api/tickets/{id}/close` | multipart: `after` (JPEG), `weight_kg`, `recovered_kg`, `reviewer`, optional `note` | status `closed`; `recovered_kg` is the part recycled or reused |
| `GET /api/tickets.csv` | | all tickets as a spreadsheet file, with who approved and who closed |
| `GET /open311/v2/requests.json?status=open\|closed` | | reviewer token; the tickets as Open311 GeoReport v2 service requests |
| `GET /open311/v2/media/{name}` | | no token; blurred still of an approved dump, 404 unless `FLYTRAP_PUBLIC_URL` is set |
| `POST /api/cameras/{id}/heartbeat` | | worker token; records that the camera is being watched |
| `GET /api/hotspots` | | per camera: `{camera_id, name, lat, lon, approved_count, open_tickets, last_event_ts}` |
| `GET /api/stats` | | `{pending, approved, rejected, open_tickets, median_minutes_dump_to_ticket, kg_removed, kg_recovered, median_hours_dump_to_clean, cleanups, still_clean, silent_cameras}`; `silent_cameras` lists cameras that reported before but not in the last 5 minutes |
| `GET /clips/{file}` | | serves stored media |
| `GET /` | | serves the web build from `api/static/` |

Access: with `FLYTRAP_REVIEWER_TOKEN` set, every route except `/api/health`, `POST /api/events`, the heartbeat and the web build needs `Authorization: Bearer <token>`; `/clips` also accepts the login cookie. `POST /api/events` and the heartbeat need `FLYTRAP_WORKER_TOKEN` in the same way.

Rules:
- Ticket `priority` = (age_hours + 2) × size weight, with small=1, medium=2, large=3, doubled for mattresses and cardboard (`keep_dry`), because recyclers can refuse them wet. Higher priority is picked up first.
- `earlier_dumps` counts approved dumps at the same camera in the 90 days before this one. After a cleanup, `dumped_again` says whether another approved dump followed, and `clean_days` how long the spot stayed clean (until that dump, or until now). `still_clean` in the stats counts closed tickets with no dump since.
- `median_minutes_dump_to_ticket` is the median of (ticket created_at − event onset_ts) over approved events.
- Every approve, reject and undo is written to an `audit_log` table: who, what, when, reason.

## Web (review console)

- Queue: pending events, newest first. Each card shows the blurred clip (autoplay muted loop), camera, onset time, confidence, size, an Approve button and a Reject button with a reason. Keyboard shortcuts: A = approve, R = reject, J/K = next/previous.
- Map: MapLibre with the free OpenFreeMap style (OSM data), no API key. Hotspot circles are sized by approved_count. Open tickets are pins, coloured by priority.
- Tickets: a list sorted by priority, with a close button.
- Stats bar from `/api/stats`.
- Accessible: real buttons, focus states, alt text, readable contrast.
- `npm run build` outputs to `../api/static`.

## Demo data

- `api/seed.py` creates `cameras.json` entries and a few demo events from any mp4 in `demo/` (gitignored).
- Demo clips will be filmed by the team (staged dumps), so the dataset is not redistributed.

## Code style

- Smallest working code; no speculative abstractions.
- Each non-trivial module gets one small test or an assert-based self-check (`pytest`).
- No secrets in the repo.
- No tool or co-author credit lines anywhere: code, comments, docs or commits.
- Do NOT run git commands. The orchestrator does all git.
