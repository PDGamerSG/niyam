# Architecture

How Niyam's parts fit together: the processes, the outside services, the main request, the data model and the deployment. Each diagram lists the files it was drawn from.

## The parts

```mermaid
flowchart LR
  cli["Command-line tool<br/>src/niyam/cli.py"]
  api["HTTP API<br/>src/niyam/api/app.py"]
  web["Web app<br/>web/src"]
  data["Corpus loaders<br/>src/niyam/data"]
  gb["Graph build and walk<br/>src/niyam/graph"]
  retrieve["BM25, vector, hybrid<br/>src/niyam/retrieve"]
  answer["Answer and judge<br/>src/niyam/answer"]
  trust["Evidence, reviews, checks<br/>src/niyam/trust"]
  temporal["Rule history<br/>src/niyam/temporal"]
  i18n["Indian languages<br/>src/niyam/i18n"]
  evals["Benchmark runner<br/>src/niyam/eval"]
  db[("HydraDB")]

  web --> api
  cli --> gb
  cli --> evals
  api --> retrieve
  api --> gb
  api --> answer
  api --> trust
  api --> temporal
  api --> i18n
  evals --> retrieve
  evals --> gb
  evals --> answer
  gb --> data
  retrieve --> data
  gb --> db
  trust --> db
```

The API and the command-line tool share the same modules. `src/niyam/api/deps.py` builds each service once per process: the passages, the retrievers, the HydraDB backend, the answerer and the translator. The web app is a static build that the API serves from `web/dist` (`src/niyam/api/routes_web.py`) and that calls the API under `/api`.

Sources: `src/niyam/cli.py`, `src/niyam/api/app.py`, `src/niyam/api/deps.py`, `src/niyam/api/routes_web.py`, `web/vite.config.ts`.

## Context

```mermaid
flowchart LR
  user["Compliance user<br/>web app or API"]
  agent["AI agent<br/>MCP client"]
  niyam["Niyam"]
  hf["Hugging Face and GitHub<br/>ObliQA-XRef corpus, pinned revisions"]
  anthropic["Anthropic API<br/>answer model, judge"]
  sarvam["Sarvam API<br/>translation"]

  user --> niyam
  agent -.-> niyam
  niyam --> hf
  niyam --> anthropic
  niyam -.-> sarvam
```

The corpus is downloaded once from the benchmark's own hosting at pinned revisions and hash-checked. The Anthropic API writes answers (and grades them in the benchmark). Sarvam is called only for questions in Indian languages and only when `SARVAM_API_KEY` is set. MCP access runs only when `make mcp` or `make mcp-http` is started. The answer step can also use the local Claude Code CLI instead of the API (`NIYAM_LLM_BACKEND=claude-cli`).

Sources: `src/niyam/data/sources.py`, `src/niyam/answer/llm.py`, `src/niyam/i18n/sarvam.py`, `Makefile`.

## Main request: `POST /ask`

```mermaid
sequenceDiagram
  participant U as Web app
  participant A as API /ask
  participant T as Sarvam
  participant R as Retriever
  participant H as HydraDB
  participant L as Answer model
  U->>A: question, retriever, language
  opt language is not English
    A->>T: translate question to English
  end
  A->>R: retrieve(question, k=10)
  R->>R: keyword seeds (BM25)
  R->>H: REFERS_TO edges of the seeds
  H-->>R: cited passages
  R-->>A: 10 passages, walk decisions
  A->>L: answer prompt with the 10 passages
  L-->>A: answer text, cited passages
  A->>H: paths between the cited passages
  A->>A: citation check, coverage
  opt language is not English
    A->>T: translate answer back
  end
  A-->>U: answer, rules, paths, checks, graph reads, bookmark
```

The default retriever is `graph`, or `NIYAM_DEFAULT_RETRIEVER` when set; the hosted service sets `graph_adaptive`. With `check_exceptions` set, `/ask` first looks for one rule next to the top results that limits them and gives it the last place in the evidence. When HydraDB is not reachable, `/ask` answers from keyword search and marks the response `degraded`.

Sources: `src/niyam/api/app.py:225`, `src/niyam/api/schemas.py:20`, `src/niyam/graph/retriever.py`, `src/niyam/graph/adaptive.py`, `src/niyam/trust/citation_check.py`, `src/niyam/trust/coverage.py`.

## Data model

```mermaid
erDiagram
  DOCUMENT ||--o{ PASSAGE : "PART_OF"
  PASSAGE ||--o{ PASSAGE : "PART_OF"
  PASSAGE ||--o{ PASSAGE : "REFERS_TO"
  PASSAGE }o--o{ TERM : "DEFINES or USES_TERM"
  OBLIGATION }o--|| PASSAGE : "FROM_PASSAGE"
  OBLIGATION }o--o{ ACTOR : "BINDS"
  DOCUMENT {
    int document_id
  }
  PASSAGE {
    string pid
    int document_id
    string passage_id
    string text
  }
  TERM {
    string name
  }
  OBLIGATION {
    string actor
    string modality
    string action
    string quote
    string condition
    string deadline
  }
```

Every `REFERS_TO` edge carries the citing phrase (`evidence`), the citation text, the resolver that matched it and a `confidence`. The graph is built from the corpus text only: 14,134 citation edges resolved from 10,793 citation mentions. Obligations and reviewers are written later, when a user extracts obligations or reviews a link. `BINDS` also points at a `Term` when the actor is a defined term.

Sources: `src/niyam/graph/schema.py`, `src/niyam/graph/citations.py`, `src/niyam/graph/build.py`, `results/graph_stats.json`.

## Deployment

```mermaid
flowchart LR
  browser["Browser<br/>niyam.pallabdas.me"]
  subgraph render["Render web service · deploy/single.Dockerfile"]
    direction TB
    uv["Uvicorn<br/>API and web/dist, port 8080"]
    node["HydraDB node<br/>127.0.0.1 only"]
    uv --> node
  end
  disk[("Persistent disk<br/>/data, 10 GB")]
  anthropic["Anthropic API"]
  sarvam["Sarvam API"]

  browser --> uv
  node --> disk
  uv --> anthropic
  uv -.-> sarvam
```

`deploy/single-entrypoint.sh` starts the HydraDB node and the API in one container, downloads the corpus and builds the graph in the background on first start. If either process stops, the container stops and Render restarts it. Render generates the HydraDB token and the write-route key; `/ask` is rate limited (10 a minute, 300 a day on the hosted service). For a larger setup, HydraDB runs as its own service from `deploy/hydradb.Dockerfile` and the API from the root `Dockerfile`. Locally, `docker-compose.yml` runs HydraDB only and the API runs with `make api`.

Sources: `render.yaml`, `deploy/single.Dockerfile`, `deploy/single-entrypoint.sh`, `deploy/hydradb.Dockerfile`, `Dockerfile`, `docker-compose.yml`, [DEPLOY.md](DEPLOY.md).
