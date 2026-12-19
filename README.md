# FlyTrap

Cameras already see illegal dumps the moment they happen. FlyTrap finds the dump in CCTV footage, blurs the people and vehicles in it, and puts a short clip in front of a sanitation reviewer. One click turns it into a cleanup ticket on a hotspot map.

Built for Arbiter Hacks V1, Theme track: Rethinking Waste.

## The problem

Oakland spent nearly $12 million cleaning up illegal dumping in fiscal year 2024-25 (Oakland City Auditor, April 2026). The usual answer, catching the dumper, mostly fails:

- The city's dumping cameras recorded 457 incidents between April 2023 and March 2024. Only 13% led to a citation, and many could not be pursued because the licence plate was not clear (ABC7, August 2024).
- In FY 2024-25, paid citations brought in just over $16,000, while the enforcement unit cost more than $2 million to run (Oakland City Auditor, April 2026).

Meanwhile the waste stays on the street until a resident complains. FlyTrap uses the same cameras for the part that works: finding the dump quickly and getting it picked up. It does not try to identify anyone.

### What cameras could reach in Oakland

We checked this against the city's public 311 data ([script](scripts/oakland_311.py), [results](docs/oakland-311.json)). Camera spots are picked from one year of dumping reports (Dec 2024 to Nov 2025) and scored on the next (Dec 2025 to Nov 2026, 22,126 reports), so they get no benefit of hindsight:

| Cameras | Share of next year's reports within 30 m | Within 50 m |
|---|---|---|
| 10 | 1.4% | 2.2% |
| 50 | 6.4% | 8.1% |
| 200 | 15.7% | 20.7% |

Fifty cameras would have had about 1,400 to 1,800 reported piles in view, before counting what the detector misses. Dumping in Oakland is spread out, so cameras cover hotspots, not the city.

The same data shows how slow cleanup is. The median report took 3 days to close in the year to Nov 2024, and 24 days in the year to Nov 2026. That wait starts after someone reports the pile, so faster detection alone does not fix it. This is why FlyTrap's ticket carries a photo, a size, a waste type and a destination, and stays open until someone proves the spot is clean.

These are estimates. 311 counts reports, not dumps; it does not say how long a pile lay there before the report; "closed" is the city's status, not proof of cleanup; and a camera within 30 m may still have its view blocked.

## How it works

1. The worker reads a video file or an RTSP stream and runs the detector, which answers two questions: was something dumped, and at what second.
2. On an alarm, the worker cuts a clip from 10 s before to 10 s after the onset and a still of the pile. People, vehicles and anything else that moves are blurred in memory before anything is encoded.
3. The worker posts the clip, still and metadata to the API, which stores them as a `pending` event in SQLite.
4. A reviewer watches the clip in the review console and approves or rejects it (keys A and R), correcting the estimated pile size if it is wrong and choosing the waste type. Every decision goes into an audit log.
5. An approved event becomes a cleanup ticket with the photo, location, confirmed size and a priority (age in hours plus two, times a size weight). It shows as a pin on the hotspot map, with a suggested destination: recycle, reuse or landfill.
6. A ticket closes only with proof: a photo of the cleaned spot, the weight removed, and how much of it was recycled or reused. The console totals these.
7. A rejected event is appended to `hard_negatives.jsonl` as a "not dumping" example for that camera, for the next retraining.

The detection method is not ours: it is the action branch of [watch-the-act-iwdd](https://github.com/angadbajwa23/watch-the-act-iwdd) by Kale and Bajwa, whose full system scores higher than our version. Our work is everything around it: turning an alarm into a blurred clip, a human decision, and a cleanup ticket.

Nothing is dispatched without a person approving it. See [docs/architecture.md](docs/architecture.md) and [docs/privacy.md](docs/privacy.md).

## Screenshots

These show the seeded demo: drawn scenes, not real footage or detections.

![Review queue with a blurred clip, size selector and approve and reject buttons](docs/img/queue.png)

![Hotspot map of Oakland with two ticket pins](docs/img/map.png)

![List of open cleanup tickets ordered by priority](docs/img/tickets.png)

## Repository layout

```
ml/      data loader, detector, baselines, camera-disjoint benchmark (bench.py)
worker/  video -> alarm -> blurred clip and still -> POST /api/events
api/     FastAPI + SQLite: events, review, tickets, hotspots, audit log; serves the web build and clips
web/     React + Vite + TypeScript + MapLibre review console
docs/    contract, architecture, privacy, data statement, model card
```

## Quickstart

Requirements: Python 3.11, Node.js 20 or newer, and `ffmpeg` on your PATH (the worker and seed script use it to write H.264). A CUDA GPU is optional; everything runs on CPU, slower.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

For CUDA, install the matching `torch` build from pytorch.org before the line above. The YOLO weights (`yolo11n.pt`) and V-JEPA 2 (about 1.5 GB) are downloaded on first use.

Run everything from the repository root.

### API and review console

```bash
cd web && npm install && npm run build && cd ..   # builds into api/static
python -m api.seed                                # optional: demo events from demo/events/, or drawn ones
uvicorn api.main:app --port 8000
```

Open http://localhost:8000. The database (`flytrap.db`) and media (`clips/`) are created in the repo root; override with `FLYTRAP_DB` and `FLYTRAP_CLIPS`. Cameras and their map positions are in `api/cameras.json`.

For frontend development, run `npm run dev` in `web/` instead of building. Vite serves on port 5173 and proxies `/api` and `/clips` to port 8000.

### Worker

```bash
# file input; uses the trained weights in ml/weights/flytrap.npz
python -m worker.run --camera cam-01 --source path/to/video.mp4

# RTSP input
python -m worker.run --camera cam-01 --source rtsp://host/stream

# no trained model needed: background-subtraction baseline
python -m worker.run --camera cam-01 --source path/to/video.mp4 --predictor framediff
```

A file does not say when it was filmed, so the worker treats it as a recording that ended when the worker started. The "dump → ticket" time is therefore real for RTSP and an assumption for files.

Add `--min-confidence 0.8` for far fewer false alarms at the cost of missed dumps (see Results).

Waste that no camera saw can be reported from a photo, which is blurred the same way:

```bash
python -m worker.report --photo pile.jpg --camera cam-01 --since 2026-12-15T09:00 --size medium
```

If the API is unreachable after three tries, the event is saved under `worker/outbox/` (already blurred). Resend with `python -m worker.run --flush-outbox`.

### Training and benchmark

Get Mivia-IWDD-500 as described in [docs/data.md](docs/data.md) and point `MIVIA_ROOT` at it.

```bash
python -m ml.action_features              # V-JEPA 2 action scores, about 2.5 h on an RTX 4050; resumable
python -m ml.train_flytrap --split train   # writes ml/weights/flytrap.npz
python -m ml.bench --predictor flytrap --folds 5 --eval-test
python -m ml.bench --predictor fixedtime --folds 5 --eval-test
python -m ml.bench --predictor firstframe --folds 5 --eval-test
python -m ml.bench --predictor framediff --folds 5 --eval-test
```

`ml.bench` fits each predictor on camera-disjoint folds of the training set, scores it with the contest rule, measures fps and peak memory, and writes `ml/results/<predictor>-<timestamp>.json`. Use `--limit N` for a quick smoke run. Feature caches go to the folder in `FLYTRAP_CACHE`.

### Tests

```bash
pytest api/tests worker/tests ml/tests
cd web && npm test
```

## Results

Every number here comes from `ml/bench.py` output saved in [ml/results/](ml/results/); `python -m ml.summary` prints the averages. Protocol: camera-disjoint 5-fold cross-validation on the 399 usable training videos, repeated with five different splits of the cameras (seeds 0 to 4), plus the held-out test split. A detection counts if it lands between 3 s before and 10 s after the labelled onset.

| Predictor | Split | Precision | Recall | F1 (range over the five splits) | Median onset error (s) | fps |
|---|---|---|---|---|---|---|
| **FlyTrap** | camera-disjoint CV | 0.681 | 0.730 | **0.704** (0.695 to 0.712) | 3.0 | 30 |
| **FlyTrap** | test | 0.774 | 0.820 | **0.796** | 4.0 | |
| Always alarm at the same second | camera-disjoint CV | 0.409 | 0.819 | 0.545 | 5.0 | |
| Always alarm at the same second | test | 0.390 | 0.780 | 0.520 | 6.0 | |
| First-frame classifier | camera-disjoint CV | 0.502 | 0.536 | 0.518 (0.511 to 0.529) | 1.9 | 6500 |
| First-frame classifier | test | 0.604 | 0.580 | 0.592 | 1.9 | |
| Frame-difference baseline | camera-disjoint CV | 0.204 | 0.296 | 0.242 | 1.8 | 1700 |
| Frame-difference baseline | test | 0.222 | 0.320 | 0.262 | 1.6 | |

"Always alarm at the same second" never looks at the video; it raises an alarm on every one, at the second that scores best on the training folds. It beats our first-frame classifier in cross-validation, so it is the floor to compare with.

The camera-disjoint score is the headline: no camera appears in both training and evaluation. The test split is easier, because 61 of its 100 videos come from camera sites also seen in training (counted by Kale and Bajwa). We chose between versions of the detector on the camera-disjoint folds, so 0.704 may be slightly optimistic; nothing was tuned on the test split.

How we got here: our first detector, built on object counts and motion, scored 0.475 and lost to the first-frame baseline ([results file](ml/results/flytrap-20261219-184949.json)). Scoring the action instead brought the five-split average to 0.691 ([results](ml/results/v1/)). The current version adds a second step that checks whether the act stands out from the rest of the video and agrees with the chosen second. That gives 0.704, and at about 28 false alarms per 200 normal videos it finds 63% of dumps instead of 56%. An earlier version of this page quoted 0.715, from a single split; rerunning that code gave up to 0.734, depending on the number of CPU threads. Training now uses one thread and we report the average.

F1 varies a lot between single folds, from 0.407 to 0.874. Hardware: RTX 4050 laptop GPU (6 GB), 1.0 GB peak GPU memory. Videos were resized to at most 960 px wide before training and testing. FlyTrap's fps is measured on 5 videos per split (20 to 39), close to real time for one camera.

Kale and Bajwa's full system reports 0.808 on unseen cameras and 0.86 on this test split. We use only its action branch, so ours is simpler and scores lower. The IWDD 2026 winner scored 0.57 on a private test set we do not have, so we make no comparison with it. Details in [docs/model-card.md](docs/model-card.md).

### False alarms

On the 200 normal videos from unseen cameras (1.52 hours), FlyTrap raises 55 alarms on average, or 36 per hour. Those clips were chosen because people and vehicles are active in them, so a quiet street should give fewer, but we have not measured one. `--min-confidence` trades missed dumps for fewer false alarms (average of the five splits):

| `--min-confidence` | False alarms per hour | Recall | Precision | F1 |
|---|---|---|---|---|
| 0 (default) | 36 | 0.73 | 0.68 | 0.704 |
| 0.5 | 26 | 0.68 | 0.73 | 0.701 |
| 0.6 | 18 | 0.63 | 0.76 | 0.692 |
| 0.7 | 11 | 0.55 | 0.81 | 0.657 |
| 0.8 | 5 | 0.43 | 0.85 | 0.571 |

For a busy street we would start at 0.6: half the false alarms for almost the same F1.

## Limitations

- False alarms are the main weakness (above). That is why a person reviews every clip.
- A stronger first-frame classifier than ours (SigLIP2, Kale and Bajwa) reports 0.687 on unseen cameras, so FlyTrap's 0.704 is a clear win over our baseline but a very narrow one over theirs.
- The detector is trained on 400 videos from one dataset. How it does on new cameras, at night, in rain, or with dumps hidden behind parked cars is not established beyond the camera-disjoint folds.
- Blurring is not complete. A person or vehicle that stands still and is never recognised stays visible: in one night test video, a parked delivery scooter was not blurred. The reviewer should reject any clip that shows someone identifiable. Blurring can also cover waste lying next to a person or vehicle.
- The automatic size is a rough guess from the box around the pile, and the box can be wrong: in one test video it sat on treetops next to a large pile. The reviewer confirms or corrects the size, because it sets the ticket's priority.
- The review console has no login. The API can require a shared token (`FLYTRAP_REVIEWER_TOKEN`), but the reviewer name is typed in, so the audit log records who claimed to act, not an authenticated identity. Put it behind your own authentication before real use.
- Weights and recycled amounts are typed in by the crew, and the suggested destination is a fixed rule per waste type; local recycling rules come first. The after photo is not blurred.
- SQLite and local files suit one site. A city-wide deployment would need a shared database and object storage.
- A second dump within 60 s of the last alarm on the same camera is treated as the same event.
- Live RTSP mode is tested with a simulated stream, not a real camera. On an RTX 4050 laptop, checking a 40 s window took 26 s from scratch; later windows reuse the seconds already scored, which took 15 s in a test that included an alarm. With other work running on the same laptop, windows with an alarm took 33 s and the worker fell behind. It then skips parts of the stream and prints a warning, so plan one machine per camera.
- In RTSP mode the predictor reads a 40 s raw window from a temporary file that is deleted after each call. See [docs/privacy.md](docs/privacy.md).

## Data and citation

FlyTrap is trained and evaluated on Mivia-IWDD-500 (https://github.com/MiviaLab/IllegalWasteDumping). The videos are not included in or redistributed by this repository. If you use the dataset, cite:

- A. Greco, A. Ricciardi, C. Sansone, B. Vento. Image and Vision Computing 174 (2026) 106125.
- T. Bouwmans et al. Illegal waste dumping detection. WACV 2026 Workshops, pp. 539-548.

The camera-disjoint protocol, camera groups, label fixes, scoring logic, and the detector's action scores and onset decoding follow watch-the-act-iwdd by Kale and Bajwa (https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence, WACV 2027 Workshops). See [docs/data.md](docs/data.md).

## License

MIT. See [LICENSE](LICENSE).
