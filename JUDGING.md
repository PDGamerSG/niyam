# Judge guide

Each judging area of *Prove It*, the HydraDB hackathon, with the command or file that shows it and what you should see. Commands run from the repository root on a clean checkout. The checks in `scripts/verify.sh` need no API key: the unit tests use fakes, and the Docker check starts the image with `.env.example`. Rerunning the answer benchmark needs `ANTHROPIC_API_KEY` (or the Claude Code CLI) and Docker for HydraDB.

## Fastest path

| Time | What to do | What you should see |
| --- | --- | --- |
| 1 minute | Open [niyam.pallabdas.me](https://niyam.pallabdas.me/) and pick a sample question | The answer beside the two rules it uses, with the citation that joins them drawn in the graph |
| 1 minute | `curl -s https://niyam.pallabdas.me/api/health` | `"status":"ok"`, the corpus at `13015 passages` and the graph `reachable` |
| About 10 minutes | `scripts/verify.sh` | Ruff, 353 pytest tests, the web lint and build, and the Docker image serving `/health`, ending with `All checks passed.` |

`scripts/verify.sh` needs Python 3.12 with uv, Node 22 with pnpm 10, and Docker. `SKIP_DOCKER=1 scripts/verify.sh` skips the image.

## Hackathon rules

| Rule | Evidence | Command or file | Expected result |
| --- | --- | --- | --- |
| HydraDB is the graph database | The regulation graph, the citation walk, path queries and graph algorithms run in HydraDB 0.5.0 | [`src/niyam/graph/hydra.py`](src/niyam/graph/hydra.py), [`docs/HYDRADB.md`](docs/HYDRADB.md), `docker-compose.yml` | Every answer from the live service lists its HydraDB reads in `graph_reads` |
| SelfGraph turns text into the graph | Passages, citations, defined terms and obligations are written through SelfGraph `insert.facts` with a strict schema | [`src/niyam/graph/schema.py`](src/niyam/graph/schema.py), [`src/niyam/graph/build.py`](src/niyam/graph/build.py), [`docs/GRAPH.md`](docs/GRAPH.md) | `results/graph_stats.json`: 14,134 citation edges from 10,793 mentions |
| A public benchmark with an official test split | ObliQA-XRef (RegNLP): 502 test questions over 13,015 ADGM passages, pinned and hash-checked | [`src/niyam/data/sources.py`](src/niyam/data/sources.py), [`docs/BENCHMARK.md`](docs/BENCHMARK.md) | Settings tuned on dev, test run once afterwards |
| Beat vector RAG on the same text with the same model | Every pipeline reads the same passages, returns 10 and uses the same answer model, prompt and judge | [`docs/RESULTS.md`](docs/RESULTS.md), [`results/test-answers.json`](results/test-answers.json) | Answer accuracy 88.8% for the graph against 69.9% for vector RAG; both rules in the top 10 for 96.4% against 72.3% |
| Accuracy, cost and latency per question | Accuracy with 95% intervals, cost through the Anthropic API, retrieval and total latency | [`docs/RESULTS.md`](docs/RESULTS.md#answer-accuracy-cost-and-latency) | $0.00067 per answer, 4.0 s median total latency, 24.8 ms median graph retrieval |
| `make eval` reruns the numbers | The benchmark runner, the report generators and `scripts/compare_eval.py` | `make eval` (or `make eval LIMIT=25` first), [`docs/BENCHMARK.md`](docs/BENCHMARK.md#how-to-reproduce) | Every published run is redone into `results/rerun/`, and each committed number is printed next to the rerun number. Retrieval scores match exactly; answer accuracy moves by a point or two. Needs Docker and one model credential |

## Engineering

| Area | Evidence | Command or file | Expected result |
| --- | --- | --- | --- |
| A real gain over a fair baseline | Matched controls: the same seeds with and without the walk | [`docs/RESULTS.md`](docs/RESULTS.md) | +22.3 points over BM25 (114 won, 2 lost, McNemar p = 1.6e-31) and +17.7 over hybrid |
| The graph does work a vector index cannot | Citation walk, shortest paths, three-hop dependents, PageRank and betweenness over citation edges | [`docs/CAPABILITIES.md`](docs/CAPABILITIES.md), [`docs/CENTRALITY.md`](docs/CENTRALITY.md) | `GET /api/passages/{pid}/dependents` and the Insight page on the live site |
| Honest limits | The plain walk costs recall on non-citation questions; the adaptive walk recovers it | [`docs/ADAPTIVE.md`](docs/ADAPTIVE.md), [`docs/BENCHMARK-GENERAL.md`](docs/BENCHMARK-GENERAL.md) | ObliQA: 68.3% adaptive against 68.4% BM25 |
| Tests | Unit tests for every package, run without HydraDB or a key | `make test` | 353 passed, 10 deselected (the deselected tests need a live HydraDB) |
| Frontend | ESLint, TypeScript and the Vite build | `cd web && pnpm lint && pnpm build` | Both succeed |
| Deployment | Docker image, Render blueprint, example environment | [`Dockerfile`](Dockerfile), [`render.yaml`](render.yaml), [`.env.example`](.env.example) | `docker run --env-file .env.example -p 8080:8080` serves `/health` with `13015 passages`; status is `degraded` until HydraDB and a model key are set |
| CI | Every push to `main` and every pull request | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | `test` (ruff, pytest), `web` (lint, build), `docker` (build, `/health`) |
| Security | Write routes need `NIYAM_API_KEY`; `/ask` is rate limited; HydraDB listens on loopback only in the hosted container | [`src/niyam/api/security.py`](src/niyam/api/security.py), [`tests/api/test_security.py`](tests/api/test_security.py) | A write without the key returns 401 |

## Go-to-market

| Area | Evidence | File |
| --- | --- | --- |
| Who needs it | Compliance officers, regulatory lawyers and risk teams at banks, fintechs and asset managers | [`docs/PLAN.md`](docs/PLAN.md) |
| Would they pay | Market size, buyers, regulation change rate, competitors and buying hurdles, with sources | [`docs/MARKET.md`](docs/MARKET.md) |
| What comes next | Measured gaps and the plan for two weeks, two months and six months | [`docs/ROADMAP.md`](docs/ROADMAP.md) |

## Documentation and license

| Area | File |
| --- | --- |
| Docs index | [`docs/README.md`](docs/README.md) |
| Architecture | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| License | Apache-2.0: [`LICENSE`](LICENSE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) |

## Known limits

The [README](README.md#known-limits) lists them. In short: only the ADGM rulebooks are ingested, and 9% of citation mentions are not resolved to a rule.
