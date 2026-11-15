# Twee stappen: eerst de kaart-app bouwen met Node, daarna de server met Python.
FROM node:22-slim AS frontend
WORKDIR /app
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./frontend
COPY src/spoorradar/web/static ./src/spoorradar/web/static
RUN pnpm build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.20 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    SPOORRADAR_HOST=0.0.0.0 SPOORRADAR_PORT=8080 SPOORRADAR_DATA_DIR=/data
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY --from=frontend /app/src/spoorradar/web/static ./src/spoorradar/web/static
RUN uv sync --frozen --no-dev
# De database en het spoortracé staan op een volume; de server draait niet als root.
RUN useradd --system --home /app spoorradar && mkdir /data && chown spoorradar /data
USER spoorradar
VOLUME /data
EXPOSE 8080
CMD ["uv", "run", "--no-sync", "spoorradar", "serve"]
