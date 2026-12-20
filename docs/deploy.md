# Deploying the console

There are two ways to show the review console. Neither runs the detector, which works next to the cameras.

## Live demo, no server

https://dakshhhhh-ops.github.io/flytrap/ is built by `npm run build:demo` and published by GitHub Actions on every push to `main`. `web/src/demo.ts` answers in place of the API with the drawn events and example photos in `demo/events/`. Nothing is uploaded or stored, and every reload starts fresh.

## Full console and API, with Docker

Any host that runs a Dockerfile can run this one. For real use, put it behind your own sign-in and mount a volume at `/data`.

- Stage `web` (node 22) runs `npm ci && npm run build`, which writes the console to `api/static`.
- Stage `media` produces demo events. If the build context has `demo/events/*/meta.json`, it uses those. Otherwise it generates 3 drawn events with OpenCV and ffmpeg. Neither tool reaches the final image.
- The final stage is `python:3.11-slim` with only `api/requirements.txt` installed: fastapi, uvicorn, python-multipart, pydantic and httpx. There is no torch and no OpenCV.
- On start, `python -m api.seed --if-empty` seeds the database only when it is empty. Then uvicorn listens on `$PORT`, default 8080.
- The SQLite database and clips live in `/data` (`FLYTRAP_DB=/data/flytrap.db`, `FLYTRAP_CLIPS=/data/clips`). Without a volume, every restart or redeploy goes back to fresh demo data. 
- Set `FLYTRAP_REVIEWER_TOKEN` and `FLYTRAP_WORKER_TOKEN` as secrets in the host's env settings. When they are unset, the endpoints are open, which is local-dev mode.
- `FLYTRAP_KEEP_DAYS` (default 30) is how long clips are kept after a rejection or a finished cleanup; 0 keeps them.

```bash
docker build -t flytrap .
docker run --rm -p 8080:8080 flytrap
curl localhost:8080/api/health   # {"ok":true}
```

### Adding your own demo events

Seed never posts raw `demo/*.mp4`, because raw clips are unblurred and some show no dump. To make real demo events, run the worker on the staged clips with an unreachable API. Each detection then lands in `worker/outbox/<id>/{meta.json,clip.mp4,still.jpg}`, already blurred. Copy those folders to `demo/events/`:

```bash
python worker/run.py --camera cam-01 --source demo/staged1.mp4 --api http://127.0.0.1:9
cp -r worker/outbox/* demo/events/
```

`.gitignore` ignores `*.mp4` except `demo/events/*/clip.mp4`, so committed demo events are included in a git-push deploy. Check every clip for anyone identifiable before committing it.
