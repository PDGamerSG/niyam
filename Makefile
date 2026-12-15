.PHONY: setup data data-general hydradb graph index eval eval-answers eval-general eval-general-run eval-compare eval-smoke api mcp mcp-http trust-demo web web-dev web-data test lint clean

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

# `make eval` calls the answer model and the judge again for every question. It writes into
# EVAL_DIR, not results/, so the committed numbers stay as they are and the two can be compared.
# The runner resumes a tag from EVAL_DIR/runs/<tag>/, so an interrupted run picks up where it stopped.
# `make eval EVAL_DIR=results` would instead resume from the committed run files and call nothing.
EVAL_DIR ?= results/rerun
EVAL := NIYAM_RESULTS_DIR=$(EVAL_DIR) $(PY) niyam eval
# LIMIT=25 runs the first 25 questions of each split through the same path, as a sample.
LIMIT ?=
LIMIT_FLAG := $(if $(LIMIT),--limit $(LIMIT))
ANSWER_RETRIEVERS := vector,bm25,hybrid,graph,graph_hybrid
GENERAL_RETRIEVERS := bm25,vector,hybrid,graph,graph_hybrid,graph_adaptive,graph_hybrid_adaptive

eval: data-general graph index ## rerun every number in results/ from scratch into $(EVAL_DIR), then compare
	$(MAKE) eval-answers eval-general-run EVAL_DIR=$(EVAL_DIR) LIMIT=$(LIMIT)
	$(PY) python scripts/compare_eval.py results $(EVAL_DIR)

eval-answers:     ## answer runs on the 502 test questions (needs HydraDB, the graph and the index)
	$(EVAL) run --split dev --tag dev-retrieval --retrievers vector,bm25,hybrid --no-answers $(LIMIT_FLAG)
	$(EVAL) run --split test --tag test-retrieval --retrievers $(ANSWER_RETRIEVERS) --no-answers $(LIMIT_FLAG)
	$(EVAL) run --split test --tag test-answers --retrievers $(ANSWER_RETRIEVERS) $(LIMIT_FLAG)
	$(EVAL) run --split test --tag test-answers-adaptive --retrievers graph_adaptive,graph_hybrid_adaptive $(LIMIT_FLAG)
	$(EVAL) run --split test --tag test-answers-adaptive-vec --retrievers graph_hybrid_adaptive_vec $(LIMIT_FLAG)
	$(EVAL) report --tag test-answers --output $(EVAL_DIR)/BENCHMARK.md

eval-general-run: ## retrieval-only runs on three test sets (needs HydraDB, the graph and the index)
	$(EVAL) general --dataset obliqa-xref --split test --retrievers $(GENERAL_RETRIEVERS) $(LIMIT_FLAG)
	$(EVAL) general --dataset obliqa --split test --retrievers $(GENERAL_RETRIEVERS) $(LIMIT_FLAG)
	$(EVAL) general --dataset obliqa-mp --split test --retrievers $(GENERAL_RETRIEVERS) $(LIMIT_FLAG)
	$(EVAL) general-report --output $(EVAL_DIR)/BENCHMARK-GENERAL.md

eval-general: data-general graph index ## retrieval on the ObliQA-XRef, ObliQA and ObliQA-MP test splits
	$(MAKE) eval-general-run EVAL_DIR=$(EVAL_DIR)

eval-compare:     ## compare a finished or partial rerun in EVAL_DIR with the committed numbers
	$(PY) python scripts/compare_eval.py results $(EVAL_DIR)

eval-smoke: graph index ## 25-question run to check the pipeline end to end, into EVAL_DIR
	$(EVAL) run --split test --limit 25 --tag smoke --retrievers $(ANSWER_RETRIEVERS)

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
