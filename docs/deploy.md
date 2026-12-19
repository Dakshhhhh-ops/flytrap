# Deploying the FlyTrap demo

The public demo is the review console plus the API, with demo events seeded at start-up. The ML worker does not run in the cloud. One `Dockerfile` at the repo root builds everything; any host that runs a Dockerfile can run it.

## What the image does

- Stage `web` (node 22) runs `npm ci && npm run build`, which writes the console to `api/static`.
- Stage `media` produces demo events. If the build context has `demo/events/*/meta.json`, it uses those. Otherwise it generates 3 synthetic events with OpenCV and ffmpeg. Neither tool reaches the final image.
- The final stage is `python:3.11-slim` with only `api/requirements.txt` installed: fastapi, uvicorn, python-multipart, pydantic and httpx. There is no torch and no OpenCV.
- On start, `python -m api.seed --if-empty` seeds the database only when it is empty. Then uvicorn listens on `$PORT`, default 8080.
- The SQLite database and clips live in `/data` (`FLYTRAP_DB=/data/flytrap.db`, `FLYTRAP_CLIPS=/data/clips`). Without a volume, every restart or redeploy goes back to fresh demo data. For a demo, that is a feature.
- Set `FLYTRAP_REVIEWER_TOKEN` and `FLYTRAP_WORKER_TOKEN` as secrets in the host's env settings. When they are unset, the endpoints are open, which is local-dev mode.

```bash
docker build -t flytrap .
docker run --rm -p 8080:8080 flytrap
curl localhost:8080/api/health   # {"ok":true}
```

### Demo events must be blurred

Seed never posts raw `demo/*.mp4`, because raw clips are unblurred and some show no dump. To make real demo events, run the worker on the staged clips with an unreachable API. Each detection then lands in `worker/outbox/<id>/{meta.json,clip.mp4,still.jpg}`, already blurred. Copy those folders to `demo/events/`:

```bash
python worker/run.py --camera cam-01 --source demo/staged1.mp4 --api http://127.0.0.1:9
cp -r worker/outbox/* demo/events/
```

Note: `.gitignore` ignores `*.mp4`, so a git-push deploy will not include `demo/events/*/clip.mp4` and falls back to synthetic events. To ship the real clips, either add `!demo/events/**` to `.gitignore` or deploy from the local folder with the CLI (`deployxa deploy` uploads the directory).

## Deployxa (sponsor)

Findings below come from the public site, docs index, pricing page and Deployxa's own Claude Code plugin. As of 9 Dec 2026 the docs pages render client-side, so some details could not be read.

- **Deploy methods.** Git push from a connected GitHub, GitLab or Bitbucket repo or a public Git URL, with automatic stack detection. Also the CLI (`npm i -g @deployxa/cli`, `deployxa login`, `deployxa deploy`), the dashboard, a REST API, a VS Code extension and an MCP server. https://docs.deployxa.com, https://www.everydev.ai/tools/deployxa
- **Dockerfile.** Custom Dockerfiles, including multi-stage ones, are supported. The homepage demo shows `Detected: Dockerfile (port 8080)`, so this image exposes 8080 and also honours `$PORT`. Rollouts are health-checked (`Health checks passed 200 OK`), and `/api/health` and `/` both return 200. https://deployxa.com, https://docs.deployxa.com/docs/dockerfile, https://docs.deployxa.com/docs/deploy-docker
- **MCP server.** `https://mcp.deployxa.com/mcp` (Streamable HTTP), with OAuth 2.1 or a `Bearer dxa_...` API key. It has 63 tools, including `deployxa_list_projects`, `deployxa_create_deployment`, `deployxa_deployment_progress`, `deployxa_get_deployment_logs` and `deployxa_diagnose_deployment`. Plugins are at https://github.com/deployxa/claude-code-plugin (also Codex and ChatGPT). Docs: https://docs.deployxa.com/docs/mcp-server
- **Pricing.** Free costs $0 and includes 3 projects, 512 MB RAM, 1 concurrent build, custom domains and HTTPS. Starter is $9/mo with 1 vCPU, 2 GB RAM and 20 GB storage. Pro is $29/mo with 2 vCPU, 4 GB RAM, 80 GB storage, managed databases and previews. https://deployxa.com/pricing. The hackathon credits are presumably applied to the account. The site does not document how. Ask the organisers or support@deployxa.com.
- **Persistent disk.** Not documented. Managed Postgres, MySQL and Redis are listed, but there is nothing about volumes for SQLite. This app does not need a disk: it re-seeds on start. Reviews made during the demo are lost on redeploy.
- **Limits.** The docs list plan quotas, build concurrency and scaling at https://docs.deployxa.com/docs/limits, but the numbers did not render. The image needs well under 512 MB RAM, since uvicorn and SQLite are about 60 MB.

Steps, not run yet because no account has been created:
1. Push the repo, then create a project in the Deployxa dashboard from the repo. Alternatively, run `deployxa deploy` from the repo root.
2. Make sure it picks up the `Dockerfile`, with port 8080.
3. Add the env secrets `FLYTRAP_REVIEWER_TOKEN` and `FLYTRAP_WORKER_TOKEN` (`deployxa env`).
4. Open the URL and check that `/api/health` returns `{"ok":true}` and the queue shows 3 or more events.

## Fallbacks (same Dockerfile)

- **Render.** In the Render dashboard, choose New, Web Service, connect the repo, pick the Docker runtime, select the Free instance and add the env vars. Render sets `$PORT`, which the image honours. Free services sleep after 15 minutes idle, with a cold start of about 1 minute, and have no disk, so the app re-seeds on wake. https://render.com/docs/free
- **Railway.** Choose New Project, then Deploy from GitHub repo. Railway auto-detects the Dockerfile and injects `$PORT`. Add a volume mounted at `/data` if reviews should survive redeploys. Railway gives a trial credit, then usage-based billing. https://docs.railway.com/guides/dockerfiles
- **Fly.io.** Run `fly launch` (detects the Dockerfile; set the internal port to 8080) and then `fly deploy`. Optionally run `fly volumes create data` and mount it at `/data` in `fly.toml`. New accounts need a card and are billed by usage. https://fly.io/docs/languages-and-frameworks/dockerfile/
