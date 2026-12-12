# syntax=docker/dockerfile:1

# ---- stage 1: build the Vue frontend -------------------------------------
FROM node:22-alpine AS web
ARG NPM_REGISTRY=https://registry.npmmirror.com
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm config set registry ${NPM_REGISTRY} \
    && npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- stage 2: python runtime ---------------------------------------------
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY backend/ /app/backend/
COPY --from=web /web/dist /app/frontend/dist

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --no-cache-dir -i ${PIP_INDEX_URL} \
    -c /app/backend/constraints.txt \
    /app/backend

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app \
    && mkdir -p /config /strm /logs \
    && chown -R app:app /config /strm /logs /app

COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV AS_DATA_DIR=/config \
    AS_STRM_ROOT=/strm \
    AS_LOG_DIR=/logs \
    AS_FRONTEND_DIST=/app/frontend/dist \
    PYTHONPATH=/app/backend \
    PORT=5000

WORKDIR /app/backend

EXPOSE 5000

ENV PUID=1000 \
    PGID=1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000/api/health')"

ENTRYPOINT ["/entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-5000}"]
