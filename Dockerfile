# FlyTrap demo image: review console + API with seeded demo events. No ML worker, no torch.

# 1. build the web console (vite writes to ../api/static)
FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# 2. demo media: use demo/events/ from the build context if present, else generate synthetic events
FROM python:3.11-slim AS media
WORKDIR /ctx
COPY . .
RUN if ls demo/events/*/meta.json >/dev/null 2>&1; then echo "using demo/events from context"; else \
      apt-get update && apt-get install -y --no-install-recommends ffmpeg && \
      pip install --no-cache-dir -r api/requirements.txt opencv-python-headless numpy && \
      python -m api.seed --export demo/events; fi

# 3. runtime
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PORT=8080 FLYTRAP_DB=/data/flytrap.db FLYTRAP_CLIPS=/data/clips
COPY api/requirements.txt api/
RUN pip install --no-cache-dir -r api/requirements.txt && mkdir -p /data
COPY api/ api/
COPY --from=web /src/api/static api/static
COPY --from=media /ctx/demo/events demo/events
EXPOSE 8080
# DB and clips live in /data (mount a volume there to keep reviews); an empty DB is re-seeded on start
CMD python -m api.seed --if-empty && exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT}
