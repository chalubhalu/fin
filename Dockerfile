# =============================================================================
# Fin — Multi-Stage Production Dockerfile (Windows 10 WSL2 / Linux)
# Non-root runtime, zero secrets baked in, SQLCipher encrypted storage
# =============================================================================

# --- Stage 1: Build Frontend Static SPA ---
FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
RUN corepack enable && corepack prepare pnpm@10.28.2 --activate || npm install -g pnpm@10.28.2
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# --- Stage 2: Hardened Python Backend + Static SPA ---
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FIN_DATA_DIR=/data \
    FIN_HOST=0.0.0.0 \
    FIN_PORT=8420

RUN apt-get update && apt-get install -y --no-install-recommends \
    libsqlcipher0 \
    sqlcipher \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user & data directory (0700)
RUN groupadd --gid 10001 fin && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin fin && \
    mkdir -p /app /data && \
    chown -R fin:fin /app /data && \
    chmod 700 /data

WORKDIR /app/backend
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist

RUN chown -R fin:fin /app

USER fin

EXPOSE 8420

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -sf -H "Host: 127.0.0.1:8420" http://127.0.0.1:8420/api/v1/health || exit 1

CMD ["sh", "-c", "exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8420}"]
