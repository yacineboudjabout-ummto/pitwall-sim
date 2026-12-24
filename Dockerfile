# The dashboard: plain files, so Node stays out of the final image.
FROM node:22-slim AS dashboard
WORKDIR /src
RUN npm install --global --silent pnpm@12.30.1
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

# A virtual environment with the package, its configs and the dashboard inside.
FROM python:3.13-slim AS package
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY configs/ configs/
COPY backend/ backend/
COPY --from=dashboard /src/out backend/pitwall/_dashboard
RUN uv sync --locked --no-dev --no-editable --compile-bytecode

FROM python:3.13-slim
LABEL org.opencontainers.image.title="Pit-Wall" \
      org.opencontainers.image.description="F1 race strategy simulator and optimizer. Unofficial project." \
      org.opencontainers.image.licenses="MIT"
RUN useradd --uid 1000 --create-home pitwall && install -d -o pitwall /data
COPY --from=package /app /app
# The compiled race loop is cached with the data, so only the first start is slow.
ENV PATH="/app/bin:$PATH" \
    PITWALL_DATA_DIR=/data \
    NUMBA_CACHE_DIR=/data/.numba \
    MPLCONFIGDIR=/tmp/matplotlib
USER pitwall
WORKDIR /home/pitwall
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s CMD \
    ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"]
CMD ["pitwall", "serve", "--demo", "--host", "0.0.0.0"]
