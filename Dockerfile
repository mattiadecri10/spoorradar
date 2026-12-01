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
# De database en het spoortracé staan op een volume. Het volume wordt als root
# gekoppeld, dus het startscript geeft de map door en laat root daarna los.
RUN useradd --system --user-group --home /app spoorradar && mkdir /data
COPY scripts/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
VOLUME /data
EXPOSE 8080
ENTRYPOINT ["docker-entrypoint.sh"]
# Rechtstreeks uit de omgeving starten: uv is tijdens het draaien niet nodig.
ENV PATH="/app/.venv/bin:$PATH"
CMD ["spoorradar", "serve"]
