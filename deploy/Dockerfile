# Stage 1: Build Vue 3 + Vite frontend automatically (zero pre-build required)
FROM node:22-bookworm-slim AS frontend-builder
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM debian:12-slim AS python-base
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
    && rm -rf /var/lib/apt/lists/*

FROM python-base AS muse-builder
WORKDIR /build
RUN python3 -m venv /build/venv
ENV PATH="/build/venv/bin:$PATH"
COPY backend/requirements-build.lock ./
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-build.lock
COPY backend/requirements-muse.txt ./
RUN python -m pip wheel --no-cache-dir --no-index --no-deps --no-build-isolation \
    --require-hashes -r requirements-muse.txt --wheel-dir /wheels

FROM python-base AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    STATIC_DIR=/app/static \
    NOVNC_DIR=/usr/share/novnc \
    DB_PATH=/app/data/muse.db \
    HOME=/home/muse

RUN apt-get update && apt-get install -y --no-install-recommends \
      chromium xvfb openbox xdotool x11vnc novnc fonts-wqy-microhei \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix

WORKDIR /app
RUN addgroup --system muse && adduser --system --ingroup muse --home /home/muse muse \
    && mkdir -p /app/data /app/static /home/muse && chown -R muse:muse /app /home/muse

RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/requirements-linux-amd64.lock ./
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-linux-amd64.lock
RUN --network=none --mount=type=bind,from=muse-builder,source=/wheels,target=/wheels \
    python -m pip install --no-cache-dir --no-index --no-deps /wheels/muse_cli-*.whl && python -m pip check

COPY backend/app ./app
COPY --from=frontend-builder /web/dist ./static

USER muse
EXPOSE 8910

HEALTHCHECK --interval=20s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8910/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8910", "--no-access-log"]
