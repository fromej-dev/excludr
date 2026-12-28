# Production image: builds the Vue frontend and serves it from the FastAPI app.

# ---- Frontend build ----
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Public company details, baked into the site. Railway passes service variables as build args.
ARG VITE_CONTACT_EMAIL
ARG VITE_COMPANY_NAME
ARG VITE_KVK_NUMBER
ARG VITE_SUPPORT_URL
RUN npm run build

# ---- API ----
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /code

# PREFECT_SERVER_ANALYTICS_ENABLED: Prefect's telemetry heartbeat writes to the temporary
# server's SQLite file and fails with "database is locked" when several flows start at once.
ENV UV_COMPILE_BYTECODE=1 \
    PATH="/code/.venv/bin:$PATH" \
    FRONTEND_DIST_PATH=/code/frontend_dist \
    PDF_STORAGE_PATH=/data/pdfs \
    PREFECT_SERVER_ANALYTICS_ENABLED=false

# Install dependencies first so this layer is cached until the lockfile changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY --from=frontend /frontend/dist ./frontend_dist

EXPOSE 8000

# Apply migrations, then serve. PORT is provided by the platform (e.g. Railway).
# --proxy-headers so client IPs (used by the login rate limiter) come from X-Forwarded-For.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
