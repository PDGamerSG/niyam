# One container with the HydraDB node and the Niyam API.
#
# For a small hosted deployment: one service, one disk. HydraDB listens on the
# loopback address only, so nothing outside the container can reach the graph.
# For anything larger, run HydraDB as its own service (see deploy/hydradb.Dockerfile).

# The web app, built to static files that the API serves.
FROM node:22-slim AS web
WORKDIR /web
RUN corepack enable && corepack prepare pnpm@10.18.0 --activate
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM ghcr.io/hydra-db/hydradb:0.5.0

USER root
COPY --from=ghcr.io/astral-sh/uv:0.12.13 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    NIYAM_DATA_DIR=/var/niyam/data \
    NIYAM_CACHE_DIR=/var/niyam/cache \
    NIYAM_VECTOR_ON_DEMAND=0 \
    NIYAM_DEFAULT_RETRIEVER=graph_adaptive \
    NIYAM_SEED_DEMO=1 \
    NIYAM_HYDRADB_URI=bolt://127.0.0.1:7687 \
    CLOUD_PROVIDER=local \
    LOCAL_PATH=/data \
    GRAPH_NAMESPACE=default \
    GRAPH_ID=default \
    GRAPH_CELL_ID=cell-0 \
    GRAPH_CELLS=cell-0 \
    GRAPH_NODE_ID=node-0 \
    GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
    GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
    GRAPH_AUTH_TOKEN_FILE=/run/hydradb/auth-token \
    GRAPH_ALLOW_PLAINTEXT=true \
    GRAPH_USAGE_REPORT_ENABLED=false \
    GRAPH_SLATE_DB_CACHE_BYTES=134217728 \
    RUST_MIN_STACK=33554432

WORKDIR /app
RUN uv python install 3.12 && uv venv --python 3.12 /opt/venv

COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --python /opt/venv/bin/python . \
    && mkdir -p /var/niyam/data /var/niyam/cache /run/hydradb /data
COPY --from=web /web/dist /app/web/dist
ENV NIYAM_WEB_DIR=/app/web/dist

COPY deploy/single-entrypoint.sh /usr/local/bin/niyam-single
RUN chmod +x /usr/local/bin/niyam-single

EXPOSE 8080
ENTRYPOINT ["niyam-single"]
