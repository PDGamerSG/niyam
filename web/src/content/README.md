# Niyam

**Team Vulcan**

- Pallab Das
- Aditya Arnav

Live link: [niyam.pallabdas.me](https://niyam.pallabdas.me/)

<p align="center">
  <img src="docs/images/hero.png" width="760"
       alt="The Niyam home page: the headline &quot;The answer is often in the rule it cites.&quot;, a question box with three sample questions, and the citation graph of 13,015 ADGM rules with a walk from one rule to the rule it cites drawn in marigold">
</p>

Judges: start with [JUDGING.md](JUDGING.md) and run `scripts/verify.sh`.

Niyam answers compliance questions about financial regulations, and it follows the cross-references to do it. Regulation is written as a web of rules that point at each other: "subject to Rule 19.17.1", "as defined in Section 102(2)". The passage that looks like the answer is often only half of it, and the other half sits in the rule it cites. Niyam finds the first rule, walks the citation to the second, and answers with both rules quoted and the path between them. It is built for compliance officers, regulatory lawyers and risk teams at banks, fintechs and asset managers, who answer questions like "may the customer still claim a refund after the deadline?" every day. *Niyam* (नियम) is the Hindi word for rule.

The repository holds the Python service (the regulation graph builder, the retrievers, the answer step, the HTTP API and the command-line tool), the web app, the benchmark harness that reproduces every number below, and the Docker and Render files for the live deployment. On the 502 test questions of the public ObliQA-XRef benchmark, keyword search plus the citation walk finds both the citing and the cited rule in the top 10 for 96.4% of questions, against 72.3% for vector RAG and 79.7% for hybrid search ([full results](docs/RESULTS.md)).

## Features

| Feature | What it does |
| --- | --- |
| Answers that follow citations | Ask a question in plain English and get an answer with every rule it used quoted, and the citation that joins them |
| Answer checks | Each answer is checked for sentences no cited rule supports and for figures no cited rule holds, and the walk says which citations it kept or dropped and why |
| Rule pages | Each rule shows what it cites, what depends on it up to three hops away, its obligations, its amendments, and its text as of any date |
| Change impact report | If a rule changes, list the rules that depend on it, the obligations to re-check and what changed, as JSON or a Markdown memo |
| Keystone and bridge rules | The Insight page ranks the rules a change would reach the furthest and the rules that join separate rulebooks |
| Review trail | Approve or reject uncertain citation links, record whether a rule applies to the firm, and export an audit memo of any answer |
| Indian languages | Ask and read answers in Hindi, Tamil, Bengali and other Indian languages |
| Agent access | The regulation graph is served read-only to AI agents as an MCP server, over stdio or HTTP with a bearer token |

The full list, with the route or command behind each capability, is in [docs/CAPABILITIES.md](docs/CAPABILITIES.md).

## How it works

A question goes from the web app to the API, which finds seed rules by keyword search and walks their citations in HydraDB before the answer model writes the answer.

```mermaid
flowchart TB
  user["Compliance user<br/>browser"]
  subgraph svc["Niyam service · FastAPI, src/niyam"]
    direction LR
    web["Web app<br/>web/, served from web/dist"] --> api["HTTP API<br/>src/niyam/api"]
    api --> seed["Seed search<br/>src/niyam/retrieve, BM25"]
    api --> walk["Citation walk<br/>src/niyam/graph"]
    api --> check["Answer checks<br/>src/niyam/trust"]
  end
  db[("HydraDB<br/>13,015 passages, 14,134 citations")]
  build["Graph build<br/>niyam graph build, SelfGraph"]
  corpus["ADGM corpus<br/>ObliQA-XRef download"]
  llm["Anthropic API<br/>answer model"]
  sarvam["Sarvam API<br/>Indian-language translation"]

  user --> web
  walk --> db
  api --> llm
  api -.-> sarvam
  corpus --> build --> db
```

Before any question is asked, `niyam graph build` turns the ADGM corpus into a graph in HydraDB through SelfGraph: each passage is a node, every resolved citation is a `REFERS_TO` edge with the citing phrase kept as evidence, and the document hierarchy and defined terms are edges too. When a question arrives, keyword search picks seed rules, the walk follows `REFERS_TO` edges in HydraDB to the rules they depend on, and the adaptive walk keeps a cited rule only when it is likely to help. The answer model writes the answer from those rules, and the trust layer checks every sentence and figure against them before the response goes back with the citation path and the HydraDB reads behind it. Questions in Indian languages are translated through Sarvam on the way in and out (dashed, because it runs only when `SARVAM_API_KEY` is set). [The architecture notes](docs/ARCHITECTURE.md) have the component diagram, the request sequence, the data model and the deployment.

## Screenshots

Taken from the live site at 1440 × 900 in Chromium, light theme, with Playwright.

<p align="center">
  <img src="docs/images/answer.png" width="860"
       alt="The Ask page with a recorded test question about records an Applicant must hand over. The retriever list is on the left, and the graph view shows the walk from MKT 2.4.7, found by search, to MKT 2.4.8, reached by the walk">
  <br><em>Ask: the answer's rules in the full graph, and the walk from the rule search found to the rule it cites.</em>
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/insight.png"
         alt="The Insight page: keystone rules ranked by PageRank over the citation graph, with FSMR Schedule 1 first, and the top 20 rules marked in the graph"></td>
    <td width="50%"><img src="docs/images/benchmark.png"
         alt="The Benchmark page: bars for both rules in the top 10, from 72.3% for vector search to 97.4% for the graph with hybrid seeds"></td>
  </tr>
  <tr>
    <td><em>Insight: keystone rules from HydraDB PageRank and betweenness.</em></td>
    <td><em>Benchmark: both rules in the top 10, with 95% intervals.</em></td>
  </tr>
</table>

## Results

On the official test split of [ObliQA-XRef](https://huggingface.co/datasets/RegNLP/ObliQA-XRef) (502 questions, 13,015 ADGM passages), every pipeline reads the same passages, returns 10, and uses the same answer model and prompt. Settings were tuned on the dev split and the test split was run once afterwards.

| Pipeline | Both rules in top 10 | Answer accuracy | Retrieval latency p50 |
| --- | ---: | ---: | ---: |
| Vector RAG (`bge-base-en-v1.5`) | 72.3% | 69.9% | 38.6 ms |
| BM25 | 74.1% | 73.3% | 0.5 ms |
| Hybrid (BM25 + vector, rank fusion) | 79.7% | 75.7% | 44.9 ms |
| Graph (keyword seeds + citation walk in HydraDB) | 96.4% | 88.8% | 24.8 ms |
| Graph with hybrid seeds | 97.4% | 88.6% | 64.6 ms |

With the same seeds, the walk adds 22.3 points over BM25 (114 questions won, 2 lost, McNemar p = 1.6e-31). Answers were written by `claude-haiku-5-5` and graded against the reference answer by `claude-sonnet-5-5`. On 40 hand-written questions the corpus cannot answer, every pipeline refuses 92 to 98% of the time with the same prompt; the difference is on 40 answerable controls, where the graph pipeline wrongly refused none and vector RAG 5 ([docs/ABSTENTION.md](docs/ABSTENTION.md)). By rulebook, the graph pipeline's answer accuracy is higher than vector RAG's in 18 of the 24 rulebooks with test questions, the same in 5 and lower in 1, and higher than hybrid search's in 17 with none lower ([docs/BENCHMARK.md](docs/BENCHMARK.md#by-rulebook)). The adaptive walk, the general question sets, confidence intervals and the cost per question are in [docs/RESULTS.md](docs/RESULTS.md), [docs/BENCHMARK.md](docs/BENCHMARK.md) and [docs/ADAPTIVE.md](docs/ADAPTIVE.md).

With `claude-sonnet-5-5` writing the answers on all 502 test questions, the adaptive walk still leads vector RAG by 18.5 points (93.4% against 74.9%); see [docs/BENCHMARK-MODELS.md](docs/BENCHMARK-MODELS.md).

## Tech stack

| Component | Purpose | License |
| --- | --- | --- |
| [HydraDB](https://github.com/hydra-db/hydradb) 0.5.0 | Graph database: stores the regulation graph, runs the citation walk, path queries, PageRank and betweenness | Elastic License 2.0 |
| [SelfGraph](https://github.com/hydra-db/selfgraph) 0.3 | Writes the graph into HydraDB with a strict schema; relation evidence, reviews, versioned facts, the MCP server | Apache-2.0 |
| Python 3.12, FastAPI, Uvicorn, Typer | HTTP API and the `niyam` command-line tool | MIT, BSD-3-Clause |
| Neo4j Python driver | Bolt connection to HydraDB | Apache-2.0 |
| bm25s, FastEmbed (`BAAI/bge-base-en-v1.5`) | Keyword search and the local vector baseline, no paid API | MIT, Apache-2.0 |
| Anthropic Python SDK | The answer model and the benchmark judge | Apache-2.0 |
| Kùzu | Embedded store for rule history in tests and the offline demo | MIT |
| Sarvam API | Translation for questions and answers in Indian languages | Commercial API |
| React 19, Vite, Tailwind CSS 4, shadcn/ui on Base UI, Recharts | The web app | MIT |
| Docker, Render | The live deployment: HydraDB and the API in one container with a persistent disk | Tooling and hosting |

## Quick start

You need Python 3.12 with [uv](https://docs.astral.sh/uv/), Docker for HydraDB, and Node 22 with pnpm 10 for the web app. If a step fails, see [the troubleshooting guide](docs/TROUBLESHOOTING.md).

```bash
git clone https://github.com/PDGamerSG/niyam.git
cd niyam
make setup                 # Python 3.12 virtualenv with the dev extras
cp .env.example .env       # then set ANTHROPIC_API_KEY, see docs/CONFIGURATION.md
make graph                 # download the pinned corpus, start HydraDB, build the graph
make web                   # build the web app once
make api                   # http://localhost:8080, the web app and the API
```

`make eval` reruns every published number from scratch into `results/rerun/` and prints each committed number next to the rerun number. It needs Docker and one model credential: `ANTHROPIC_API_KEY`, or a logged-in Claude CLI with `NIYAM_LLM_BACKEND=claude-cli` (see [docs/BENCHMARK.md](docs/BENCHMARK.md#how-to-reproduce)). `make eval LIMIT=25` sends the first 25 questions of each split through the same path first. `make trust-demo` shows rule history and audit replay on an embedded graph with no server and no key. `make mcp` serves the graph to MCP clients. `make web-dev` runs the web app with hot reload on http://localhost:5180 next to `make api`.

### Checks

Run every check with one command: `scripts/verify.sh`. Or one at a time:

```bash
make lint                          # ruff on src and tests
make test                          # pytest, no database or key needed
cd web && pnpm lint && pnpm build  # ESLint, TypeScript and the Vite build
docker build -t niyam .            # the API image with the web app inside
```

The `ci` workflow in `.github/workflows/ci.yml` runs these on every pull request and push to `main`: the `test` job runs ruff and pytest, the `web` job runs ESLint and the build, and the `docker` job builds the image, starts it with `.env.example` and polls `/health`.

### Deploy

The live site runs on Render from `render.yaml`: one web service built from `deploy/single.Dockerfile`, with HydraDB and the API in one container and the graph on a 10 GB persistent disk. `autoDeploy` is on, so Render redeploys on every push to the branch the blueprint is connected to. Set `ANTHROPIC_API_KEY` (and `SARVAM_API_KEY` for Indian languages) in the Render dashboard; the HydraDB token and the write-route key are generated by Render. Steps are in [docs/DEPLOY.md](docs/DEPLOY.md).

## Repository map

| Path | What it holds |
| --- | --- |
| `src/niyam/data` | Pinned, hash-checked benchmark download and loaders |
| `src/niyam/graph` | Citation resolver, SelfGraph schema, HydraDB build, graph retriever, adaptive walk, centrality |
| `src/niyam/retrieve` | BM25, vector RAG baseline and hybrid search |
| `src/niyam/answer` | LLM client, answer prompt, judge and price table |
| `src/niyam/eval` | Metrics, benchmark runner and reports |
| `src/niyam/api` | FastAPI app, routes, schemas and write-route security |
| `src/niyam/trust` | Citation evidence, reviews, obligations and answer checks |
| `src/niyam/temporal` | Rule versions, as-of queries, what changed and replay |
| `src/niyam/i18n` | Indian-language questions and answers through Sarvam |
| `web/` | The web app (Vite, React, shadcn/ui) |
| `tests/` | 353 pytest tests, run without HydraDB or an API key |
| `results/` | Committed benchmark results that the docs and the web app read |
| `scripts/` | Web data export, adaptive walk fitting, measurement scripts, `verify.sh` |
| `deploy/`, `Dockerfile`, `docker-compose.yml`, `render.yaml` | Local HydraDB, the API image and the Render deployment |
| `docs/` | Architecture, benchmark, API and operations docs |

## Documentation

- [Judge guide](JUDGING.md): each scoring area mapped to a command, a file and the expected result.
- [Docs index](docs/README.md): every doc in `docs/` with one line on what it covers.
- [Architecture](docs/ARCHITECTURE.md): how the parts fit together, the request flow, the data model and the deployment.
- [Configuration](docs/CONFIGURATION.md): every environment variable, its default, and what reads it.
- [User guide](docs/user-guide.md): each page of the web app and what it does.
- [Troubleshooting](docs/TROUBLESHOOTING.md): setup and deploy problems and their fixes.
- [Benchmark results](docs/RESULTS.md), [API reference](docs/API.md), [HydraDB reads](docs/HYDRADB.md), [trust features](docs/TRUST.md), [plan](docs/PLAN.md) and [roadmap](docs/ROADMAP.md).

## Known limits

- Only one regulator is ingested: the 40 ADGM rulebooks from the benchmark.
- 975 of 10,793 citation mentions (9%) are not resolved to a rule, so the walk cannot follow them.
- The plain citation walk costs recall on questions that do not depend on a citation (ObliQA-MP: 16.6% against 23.3% for BM25). The adaptive walk removes most of that loss, and the live service uses it by default.
- The live instance has one CPU and does not build the vector index, so the vector-seeded retrievers run with keyword seeds there and the response says so.
- `/ask` answers from the current corpus. Dated text is read through the history routes, and an amendment does not recompute a rule's citation edges.
- One shared key protects the write routes. There are no user accounts, and reviewer names are free text.
- The benchmark's reference answers are synthetic, not written by lawyers, and the run-to-run variation of the answer model and judge is not measured.
- Answers are research output, not legal advice.

## License

Apache-2.0. See [LICENSE](LICENSE) and the [third-party notices](THIRD_PARTY_NOTICES.md). The ADGM regulations and the ObliQA-XRef benchmark belong to their owners and are downloaded from the benchmark's own hosting, not redistributed here.
