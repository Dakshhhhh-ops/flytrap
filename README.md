# FlyTrap

Cameras already see illegal dumps the moment they happen. FlyTrap finds the dump in CCTV footage, blurs every person and vehicle in it, and puts a short clip in front of a sanitation reviewer. One click turns it into a cleanup ticket on a hotspot map.

Built for Arbiter Hacks V1, Theme track: Rethinking Waste.

## The problem

Oakland spent nearly $12 million cleaning up illegal dumping in fiscal year 2024-25 (Oakland City Auditor, April 2026). The usual answer, catching the dumper, mostly fails:

- The city's dumping cameras recorded 457 incidents between April 2023 and March 2024. Only 13% led to a citation, and many could not be pursued because the licence plate was not clear (ABC7, August 2024).
- In FY 2024-25, paid citations brought in just over $16,000, while the enforcement unit cost more than $2 million to run (Oakland City Auditor, April 2026).

Meanwhile the waste stays on the street until a resident complains. FlyTrap uses the same cameras for the part that works: finding the dump quickly and getting it picked up. It does not try to identify anyone.

## How it works

1. The worker reads a video file or an RTSP stream and runs the detector, which answers two questions: was something dumped, and at what second.
2. On an alarm, the worker cuts a clip from 10 s before to 10 s after the onset and a still of the pile. Every person and vehicle is blurred in memory before anything is encoded.
3. The worker posts the clip, still and metadata to the API, which stores them as a `pending` event in SQLite.
4. A reviewer watches the clip in the review console and approves or rejects it (keys A and R). Every decision goes into an audit log.
5. An approved event becomes a cleanup ticket with the photo, location, size estimate and a priority (age in hours times a size weight). It shows as a pin on the hotspot map.
6. A rejected event is appended to `hard_negatives.jsonl` as a "not dumping" example for that camera, for the next retraining.

Nothing is dispatched without a person approving it. See [docs/architecture.md](docs/architecture.md) and [docs/privacy.md](docs/privacy.md).

## Screenshots

[TBD: review queue]

[TBD: hotspot map with ticket pins]

[TBD: ticket list]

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

For CUDA, install the matching `torch` build from pytorch.org before the line above. The YOLO weights (`yolo11n.pt`) are downloaded by ultralytics on first use.

Run everything from the repository root.

### API and review console

```bash
cd web && npm install && npm run build && cd ..   # builds into api/static
python -m api.seed                                # optional: demo events from demo/*.mp4, or synthetic clips
uvicorn api.main:app --port 8000
```

Open http://localhost:8000. The database (`flytrap.db`) and media (`clips/`) are created in the repo root; override with `FLYTRAP_DB` and `FLYTRAP_CLIPS`. Cameras and their map positions are in `api/cameras.json`.

For frontend development, run `npm run dev` in `web/` instead of building. Vite serves on port 5173 and proxies `/api` and `/clips` to port 8000.

### Worker

```bash
# file input, trained FlyTrap model
python -m worker.run --camera cam-01 --source path/to/video.mp4 --weights path/to/flytrap.pkl

# RTSP input
python -m worker.run --camera cam-01 --source rtsp://host/stream --weights path/to/flytrap.pkl

# no trained model needed: background-subtraction baseline
python -m worker.run --camera cam-01 --source path/to/video.mp4 --predictor framediff
```

If the API is unreachable after three tries, the event is saved under `worker/outbox/` (already blurred). Resend with `python -m worker.run --flush-outbox`.

### Training and benchmark

Get Mivia-IWDD-500 as described in [docs/data.md](docs/data.md) and point `MIVIA_ROOT` at it.

```bash
python -m ml.train_flytrap --split train --out path/to/flytrap.pkl
python -m ml.bench --predictor flytrap --folds 5 --eval-test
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

Every number here comes from `ml/bench.py` output saved in [ml/results/](ml/results/). Protocol: camera-disjoint 5-fold cross-validation on the 399 usable training videos, plus the held-out test split. A detection counts if it lands between 3 s before and 10 s after the labelled onset.

| Predictor | Split | Precision | Recall | F1 | Median onset error (s) | fps |
|---|---|---|---|---|---|---|
| FlyTrap | camera-disjoint CV | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| FlyTrap | test | [TBD] | [TBD] | [TBD] | [TBD] | |
| First-frame classifier | camera-disjoint CV | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| Frame-difference baseline | camera-disjoint CV | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |

Hardware: [TBD]. Median minutes from dump to ticket in the demo: [TBD] (from `/api/stats`).

The IWDD 2026 winner scored 0.57 on a private test set we do not have, so we make no comparison with it. Details in [docs/model-card.md](docs/model-card.md).

## Limitations

- The detector is trained on 400 videos from one dataset. How it does on new cameras, at night, in rain, or with dumps hidden behind parked cars is not established beyond the camera-disjoint folds.
- Blurring depends on a COCO person and vehicle detector. A person it misses is not blurred; the reviewer should reject any clip where that happens.
- The size estimate is an area-fraction rule with thresholds set by eye.
- The review console has no login. The reviewer name is typed in, so the audit log records who claimed to act, not an authenticated identity. Put it behind your own authentication before real use.
- SQLite and local files suit one site. A city-wide deployment would need a shared database and object storage.
- In RTSP mode the predictor reads a 40 s raw window from a temporary file that is deleted after each call. See [docs/privacy.md](docs/privacy.md).

## Data and citation

FlyTrap is trained and evaluated on Mivia-IWDD-500 (https://github.com/MiviaLab/IllegalWasteDumping). The videos are not included in or redistributed by this repository. If you use the dataset, cite:

- A. Greco, A. Ricciardi, C. Sansone, B. Vento. Image and Vision Computing 174 (2026) 106125.
- T. Bouwmans et al. Illegal waste dumping detection. WACV 2026 Workshops, pp. 539-548.

The camera-disjoint protocol, camera groups, label fixes and scoring logic follow watch-the-act-iwdd by Kale and Bajwa (https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence, WACV 2027 Workshops). See [docs/data.md](docs/data.md).

## License

MIT. See [LICENSE](LICENSE).
