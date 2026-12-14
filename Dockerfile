# The Niyam HTTP API.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NIYAM_DATA_DIR=/var/niyam/data \
    NIYAM_CACHE_DIR=/var/niyam/cache

WORKDIR /app
RUN pip install uv==0.12.13

COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system .

COPY scripts/start-api.sh /usr/local/bin/start-api
RUN chmod +x /usr/local/bin/start-api && mkdir -p /var/niyam/data /var/niyam/cache

EXPOSE 8080
CMD ["start-api"]
