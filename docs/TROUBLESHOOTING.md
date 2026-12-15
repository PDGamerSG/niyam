# Troubleshooting

Fixes for problems the setup makes likely. Each entry names the symptom, the cause and the fix.

## Setup

### `uv: command not found` during `make setup`

The Makefile runs everything through uv. Install it, then run `make setup` again.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Port 7687 is already in use when HydraDB starts

Another HydraDB or Neo4j server holds the Bolt port. Pick another port and point Niyam at it. Set both variables, because Compose publishes the port and Niyam connects to the URI.

```bash
export NIYAM_HYDRADB_BOLT_PORT=7688
export NIYAM_HYDRADB_URI=bolt://127.0.0.1:7688
make hydradb
```

### HydraDB stops during the first `make graph` on Docker Desktop

Compose limits the container to 1.5 GiB and the first full load needs that memory to itself. On a shared Docker Desktop host the first load ran out of memory. Give Docker more memory, or run an isolated Docker context such as Colima with two CPUs and 4 GiB. `make graph` is safe to run again: it compares stored facts and finishes missing batches. Details are in [GRAPH.md](GRAPH.md).

### `HydraDB query failed. Check 'make hydradb' and NIYAM_HYDRADB_URI/token.`

The API or the command-line tool cannot reach HydraDB. Start it with `make hydradb`, check that `NIYAM_HYDRADB_URI` and `NIYAM_HYDRADB_TOKEN` in `.env` match the running node, and check `curl http://127.0.0.1:9090/readyz`.

### `No LLM backend is available.`

`/ask` and the benchmark need a model. Set `ANTHROPIC_API_KEY` in `.env`, or install the Claude Code CLI and set `NIYAM_LLM_BACKEND=claude-cli`. Retrieval, the graph routes and `make test` work without either.

## Running

### `/ask` responses say `degraded`

The graph is not reachable or not loaded yet, so `/ask` answered from keyword search. The response lists the reason in `degraded_reasons`. `GET /health` shows whether the graph is reachable. On a fresh container, wait for the background graph build to finish (`/var/niyam/graph-build.log`).

### The first question with a vector-seeded retriever takes minutes

`vector`, `hybrid` and the hybrid graph retrievers need the embedding index. Built inside a request, it embeds all 13,015 passages. Build it once beforehand with `make index`. With `NIYAM_VECTOR_ON_DEMAND=0` the API does not build it in a request, and serves those retrievers with keyword seeds instead.

### Questions in Hindi or other Indian languages come back in English, or fail

`SARVAM_API_KEY` is not set. `/health` reports `SARVAM_API_KEY not set; English only`. Set the key and restart the API.

### The web app says 401 or 429

401: the API sets `NIYAM_API_KEY` and the change needs it. Add the key with the key button in the header. 429: `/ask` is rate limited (`NIYAM_ASK_PER_MINUTE`, `NIYAM_ASK_DAILY_LIMIT`). Wait and ask again.

## Build

### `pnpm install --frozen-lockfile` fails in `make web`

`web/package.json` and `web/pnpm-lock.yaml` differ. Run `cd web && pnpm install` to update the lockfile, then commit both files. Use pnpm 10 (the Dockerfile pins 10.18.0).

### `make api` serves the API but not the web app

The API serves `web/dist` only when it exists. Run `make web` first, or set `NIYAM_WEB_DIR` to another build.

## Deploy

### The hosted service answers, but the vector-seeded retrievers run with keyword seeds

The one-CPU Render instance does not build the vector index (`NIYAM_WARM_VECTOR_INDEX=0`), so those retrievers fall back and say so. See [DEPLOY.md](DEPLOY.md) for the options.

### The graph is empty after a deploy

The graph lives on the persistent disk at `/data`. If the disk was replaced, the entrypoint rebuilds the graph in the background on start. To force a rebuild, run `niyam graph build --rebuild` in the service shell. A rebuild deletes reviews and obligations stored in the same namespace.
