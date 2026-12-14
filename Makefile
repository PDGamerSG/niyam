.PHONY: setup data data-general hydradb graph index eval eval-general eval-smoke api mcp mcp-http trust-demo web web-dev web-data test lint clean

PY := uv run

setup:            ## create the virtualenv and install
	uv venv --python 3.12
	uv pip install -e ".[dev]"

data:             ## download the pinned ObliQA-XRef splits and the ADGM passage corpus
	$(PY) niyam data download

data-general:     ## download the pinned ObliQA and ObliQA-MP dev and test files
	$(PY) niyam data download --corpus obliqa
	$(PY) niyam data download --corpus obliqa-mp

hydradb:          ## start a local HydraDB node
	mkdir -p .hydradb/store
	test -f .hydradb/auth-token || (printf '%s\n' 'local-development-token-32-bytes' > .hydradb/auth-token && chmod 600 .hydradb/auth-token)
	docker compose up -d hydradb
	$(PY) niyam graph wait

graph: data hydradb ## turn the corpus into the regulation graph in HydraDB
	$(PY) niyam graph build

index: data       ## build the vector index used by the vector RAG baseline
	$(PY) niyam index build

eval: graph index ## rerun every number in results/ on the official test split
	$(PY) niyam eval run --split test
	$(PY) niyam eval report
	$(MAKE) eval-general

GENERAL_RETRIEVERS := bm25,vector,hybrid,graph,graph_hybrid,graph_adaptive,graph_hybrid_adaptive

eval-general: data-general graph index ## retrieval on the ObliQA-XRef, ObliQA and ObliQA-MP test splits
	$(PY) niyam eval general --dataset obliqa-xref --split test --retrievers $(GENERAL_RETRIEVERS)
	$(PY) niyam eval general --dataset obliqa --split test --retrievers $(GENERAL_RETRIEVERS)
	$(PY) niyam eval general --dataset obliqa-mp --split test --retrievers $(GENERAL_RETRIEVERS)
	$(PY) niyam eval general-report

eval-smoke: graph index ## 25-question run to check the pipeline end to end
	$(PY) niyam eval run --split test --limit 25 --tag smoke

api:              ## serve the HTTP API
	$(PY) uvicorn niyam.api.app:app --reload --port 8080

mcp:              ## serve the regulation graph to MCP clients over stdio, read-only
	SELFGRAPH_STORE=hydradb \
	SELFGRAPH_URI="$${NIYAM_HYDRADB_URI:-bolt://127.0.0.1:7687}" \
	SELFGRAPH_AUTH="$${NIYAM_HYDRADB_USER:-neo4j}:$${NIYAM_HYDRADB_TOKEN:-local-development-token-32-bytes}" \
	SELFGRAPH_NAMESPACE=niyam-regulations \
	SELFGRAPH_READ_ONLY=1 \
	uv run --extra mcp selfgraph mcp --read-only

# The token goes to SelfGraph through SELFGRAPH_MCP_TOKEN, not --token, so it does not
# show in the process list. NIYAM_MCP_HOST=0.0.0.0 serves other machines (put TLS in front).
mcp-http:         ## serve the regulation graph to MCP clients over HTTP, read-only, token from NIYAM_MCP_TOKEN
	@if [ $${#NIYAM_MCP_TOKEN} -lt 16 ]; then \
		echo "mcp-http: set NIYAM_MCP_TOKEN to a token of at least 16 characters, for example:" >&2; \
		echo "  export NIYAM_MCP_TOKEN=\$$(openssl rand -hex 32)" >&2; \
		exit 1; \
	fi
	@echo "MCP over HTTP, read-only: http://$${NIYAM_MCP_HOST:-127.0.0.1}:$${NIYAM_MCP_PORT:-8765}/mcp"
	@SELFGRAPH_STORE=hydradb \
	SELFGRAPH_URI="$${NIYAM_HYDRADB_URI:-bolt://127.0.0.1:7687}" \
	SELFGRAPH_AUTH="$${NIYAM_HYDRADB_USER:-neo4j}:$${NIYAM_HYDRADB_TOKEN:-local-development-token-32-bytes}" \
	SELFGRAPH_NAMESPACE=niyam-regulations \
	SELFGRAPH_READ_ONLY=1 \
	SELFGRAPH_MCP_TOKEN="$$NIYAM_MCP_TOKEN" \
	uv run --extra mcp selfgraph mcp --read-only --transport http \
		--host "$${NIYAM_MCP_HOST:-127.0.0.1}" --port "$${NIYAM_MCP_PORT:-8765}"

trust-demo:       ## rule history and audit replay on an embedded graph, no server or key
	$(PY) python -m niyam.temporal.demo

web-data:         ## rebuild the web app's graph, benchmark and example files from data/ and results/
	$(PY) python scripts/export_web_data.py

web:              ## build the web app; `make api` then serves it at http://localhost:8080
	cd web && pnpm install --frozen-lockfile && pnpm build

web-dev:          ## web app with hot reload on http://localhost:5180 (run `make api` too)
	cd web && pnpm install && pnpm dev

test:
	$(PY) pytest

lint:
	$(PY) ruff check src tests

clean:
	docker compose down
	rm -rf .hydradb .cache
