# The Niyam HTTP API.

# The web app, built to static files that the API serves.
FROM node:22-slim AS web
WORKDIR /web
RUN corepack enable && corepack prepare pnpm@10.18.0 --activate
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NIYAM_DATA_DIR=/var/niyam/data \
    NIYAM_CACHE_DIR=/var/niyam/cache

WORKDIR /app
RUN pip install uv==0.12.13

COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system .
COPY --from=web /web/dist /app/web/dist
ENV NIYAM_WEB_DIR=/app/web/dist

COPY scripts/start-api.sh /usr/local/bin/start-api
RUN chmod +x /usr/local/bin/start-api && mkdir -p /var/niyam/data /var/niyam/cache

EXPOSE 8080
CMD ["start-api"]
