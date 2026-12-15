# Niyam

**Compliance answers that follow the cross-references.**

Financial regulation is written as a web of rules that point at each other. "Subject to Rule 19.17.1", "as defined in Section 102(2)", "except where Chapter 4 applies". The passage that looks like the answer is often only half of it; the other half sits in the rule it cites. Vector search finds the first half. Niyam builds the regulation as a graph in [HydraDB](https://github.com/hydra-db/hydradb) with [SelfGraph](https://github.com/hydra-db/selfgraph), walks the citation, and answers with both rules, the path between them and the quoted source.

*Niyam* (नियम) is the Hindi word for rule.

**Live:** https://niyam.pallabdas.me (web app and API; the API is under `/api`, for example `/api/health`). The live service answers with the adaptive walk (`graph_adaptive`) by default; the other retrievers can be chosen per question. The vector-seeded retrievers run with keyword seeds there, because the instance does not build the dense index ([docs/DEPLOY.md](docs/DEPLOY.md)).

## Who it is for

Compliance officers, regulatory lawyers and risk teams at banks, fintechs and asset managers. They answer questions like "may the customer still claim a refund after the deadline?" every day, and each wrong answer is a regulatory finding. See [docs/PLAN.md](docs/PLAN.md) for the market, the product plan and the research behind this choice.

## Benchmark

[ObliQA-XRef](https://huggingface.co/datasets/RegNLP/ObliQA-XRef) (RegNLP) is a public benchmark for citation-dependent regulatory question answering. Every question is anchored in a real source-to-target cross-reference between two passages of the Abu Dhabi Global Market (ADGM) financial regulations. The benchmark's judge marked the citing passage alone as insufficient for all 502 test questions, and the cited passage alone as insufficient for 480 of them.

| | |
|---|---|
| Documents | 40 ADGM regulatory documents, 13,015 passages |
| Official split | train 3,993, dev 497, **test 502** |
| Gold | reference answer and the source and target passage for every question |
| Reported on | the official test split only; settings are tuned on dev |

Every pipeline reads the same 13,015 passages, returns the same number of passages (10) and uses the same answer model and prompt. Settings were chosen on dev; test was run afterwards.

### Results on the official test split (502 questions)

Both@10 is the share of questions where both the citing rule and the cited rule are in the top 10. For 480 of the 502 test questions the benchmark marks neither passage as sufficient on its own.

| Pipeline | Both@10 | Recall@10 | Retrieval latency p50 |
|---|---:|---:|---:|
| Vector RAG (`bge-base-en-v1.5`) | 72.3% | 85.6% | 38.6 ms |
| BM25 | 74.1% | 86.7% | 0.5 ms |
| Hybrid (BM25 + vector, rank fusion) | 79.7% | 89.6% | 44.9 ms |
| **Graph** (keyword seeds + citation walk in HydraDB, no vectors) | **96.4%** | **97.9%** | 24.8 ms |
| **Graph with hybrid seeds** | **97.4%** | **98.6%** | 64.6 ms |

**Matched controls.** The same seeds, with and without the graph walk:

| Control | With the walk | Both@10 gain | Questions won / lost | McNemar p |
|---|---|---:|---:|---:|
| BM25 | Graph | +22.3 points | 114 / 2 | 1.6e-31 |
| Hybrid | Graph with hybrid seeds | +17.7 points | 92 / 3 | 7.2e-24 |

The graph is built from the corpus text only: 14,134 citation edges resolved from 10,793 citation mentions (91% resolved). The benchmark's gold pairs are never used to build it. Retrieval makes no paid API call for any pipeline.

Full tables with confidence intervals, pair diagnostics and breakdowns: [docs/BENCHMARK.md](docs/BENCHMARK.md). The benchmark's reference answers are synthetic, not written by lawyers. Its judge marks every test answer as supported by the two passages; its separate, optional answer-validation stage is not marked as passed for the test rows.

### Other questions on the same corpus, and the adaptive walk

The plain citation walk is built for questions that depend on a cross-reference. On general obligation questions it costs recall, because walked passages take places in the top 10 that better keyword matches would have had. The adaptive walk (`graph_adaptive`) decides for each walked passage whether it earns its place, and says why.

All gold passages in the top 10, on three RegNLP test sets over the same 13,015 passages (retrieval only):

| Retriever | ObliQA-XRef, citation-dependent (502) | ObliQA, general (2,786) | ObliQA-MP, multi-passage (447) |
|---|---:|---:|---:|
| BM25 | 74.1% | 68.4% | 23.3% |
| Hybrid | 79.7% | 71.1% | 25.3% |
| Graph | **96.4%** | 63.0% | 16.6% |
| Graph with hybrid seeds | **97.4%** | 65.2% | 18.1% |
| **Graph, adaptive walk** | **95.4%** | **68.3%** | **23.7%** |
| **Graph with hybrid seeds, adaptive walk** | **96.2%** | 70.5% | **25.7%** |
| **Graph with hybrid seeds, adaptive walk with vector input** | **96.6%** | 70.9% | **25.7%** |

- With keyword seeds, the adaptive walk keeps the citation win within one point and matches BM25 on the general sets.
- With hybrid seeds, it keeps the citation win but is 0.5 points below hybrid on ObliQA (p = 0.017), because it reads keyword scores only. A variant that also reads the question's vector similarity (`graph_hybrid_adaptive_vec`, fitted on dev) closes most of that gap: 0.14 points below hybrid, not significant (p = 0.52), and 14 questions won to 3 lost against the keyword-only version (p = 0.013).
- The settings were fitted on the development splits. The test sets were run once, afterwards.
- It makes the same two HydraDB reads as the plain walk and adds about one millisecond.

Method and full tables: [docs/ADAPTIVE.md](docs/ADAPTIVE.md), [docs/BENCHMARK-GENERAL.md](docs/BENCHMARK-GENERAL.md). Answer accuracy for the adaptive walk is in the next section.

### Answer accuracy, cost and latency

Every question was then answered by `claude-haiku-5-5` from the 10 retrieved passages, with one prompt for all pipelines, and graded against the benchmark's reference answer by `claude-sonnet-5-5`. The judge sees neither the pipeline nor the passages.

| Pipeline | Answer accuracy | 95% interval |
|---|---:|---|
| Vector RAG | 69.9% | 65.7 to 73.9 |
| BM25 | 73.3% | 69.3 to 76.9 |
| Hybrid | 75.7% | 71.9 to 79.3 |
| **Graph** | **88.8%** | 86.1 to 91.4 |
| **Graph with hybrid seeds** | **88.6%** | 85.7 to 91.2 |
| Graph, adaptive walk | 87.1% | 84.1 to 89.8 |
| Graph with hybrid seeds, adaptive walk | 87.6% | 84.7 to 90.6 |
| **Graph with hybrid seeds, adaptive walk with vector input** | **90.0%** | 87.4 to 92.6 |

The adaptive walk ran later with the same model, prompt, judge and backend. On these citation-dependent questions it is 1.8 and 1.0 points below the plain walk, which is not significant (McNemar p = 0.24 and 0.58); it is built for the general question sets above. The variant that also reads vector similarity reached 90.0%, the highest of all pipelines, but its lead over the plain walk (1.2 points, p = 0.48) is within the run-to-run variation of the model and judge, which is not measured.

Against vector RAG, the graph pipeline answers 114 questions correctly that vector RAG gets wrong, and loses 19. With the same seeds, the walk adds 15.5 points over BM25 (98 won, 20 lost) and 12.9 points over hybrid (88 won, 23 lost).

| Per question, measured through the Anthropic API (hybrid pipeline, 502 questions) | |
|---|---:|
| Answer cost | $0.00067 |
| Total latency, median | 4.0 s |
| Total latency, 95th percentile | 6.6 s |

Every pipeline sends the same number of passages in the same prompt, so cost per question is the same to within a few percent. The graph walk adds 25 ms of retrieval at the median and no model call. The accuracy run itself went through a command-line model backend whose per-call overhead makes its cost and latency columns unrepresentative; [docs/BENCHMARK.md](docs/BENCHMARK.md) explains which number came from where.

## Run it

```bash
make setup      # Python 3.12 virtualenv
cp .env.example .env   # add ANTHROPIC_API_KEY
make eval       # downloads the data, starts HydraDB, builds the graph, reruns every number
```

`make eval-smoke` runs 25 questions first. `make api` serves the HTTP API. `make test` runs the unit tests without a database or a key.

## What it does

| For the compliance user | How | Built on |
|---|---|---|
| Ask a question, get an answer with the rules used and the citation path | `POST /ask`, `niyam ask` | graph retrieval in HydraDB |
| See how two rules are connected | `GET /paths`, `niyam graph path` | HydraDB `algo.SPpaths` |
| See how an answer's sources cite each other | `connections` in `/ask` | HydraDB `algo.MSpaths` |
| If this rule changes, what depends on it, to three hops | `GET /passages/{pid}/dependents` | HydraDB `algo.SSpaths` |
| The most-cited rules, and which rulebooks cite which | `GET /rules/most-cited`, `GET /documents/citations` | Cypher aggregates |
| Keystone rules (a change reaches the most of the rulebook) and bridge rules (they join separate parts) | `GET /rules/centrality`, the Insight page | HydraDB `gds.pageRank`, `gds.betweenness` and `algo.degree` on a citation-only edge type |
| The source record behind every citation link | `GET /citations/{from}/{to}` | SelfGraph relation evidence |
| Approve or reject an uncertain link, with a review trail | `POST /citations/{from}/{to}/review` | SelfGraph certification and decisions |
| Every "must" in a passage as a record: actor, action, condition, deadline | `POST /passages/{pid}/obligations` | LLM extraction into SelfGraph entities, quotes verified |
| A rule is amended: history, the text as of a date, what changed | `POST /amendments`, `/history`, `/as-of`, `/changes` | SelfGraph versioned facts, supersede, `diff` |
| The rule as the firm knew it on a past date | `GET /passages/{pid}/replay` | SelfGraph effective time and knowledge time |
| A check on every answer: unsupported sentences and invented figures | `citation_check` in `/ask` | SelfGraph `check_citations` plus a strict figure check |
| Which graph state produced this answer | `graph_bookmark` in `/ask` | HydraDB bookmarks and consistency modes |
| Every HydraDB read behind an answer, with its time, rows and bookmark | `graph_reads` and `request_id` in `/ask` | Bolt transaction metadata `hydradb.correlation_id` and `hydradb.caller.step` |
| A warning when the question names something the corpus does not contain | `coverage` in `/ask` | the corpus vocabulary, no threshold |
| Which citations the adaptive walk kept or dropped, and why | `walk` in `/ask` | the walk's scorer over HydraDB citation reads |
| A change impact report: dependents, obligations to re-check, changes, as JSON or a Markdown memo | `GET /passages/{pid}/impact-report` | HydraDB `algo.SSpaths`, SelfGraph obligations, reviews and `diff` |
| An audit memo of an answer, with each citation's review status | "Export audit memo" in the web app | `/ask` plus `GET /citations/{from}/{to}` |
| Ask and read in Hindi, Tamil, Bengali and other Indian languages | `language` in `/ask` | Sarvam |
| The regulation graph as a tool for an agent | `make mcp` | SelfGraph MCP server, read-only |
| The same tools over HTTP, with a bearer token | `make mcp-http` | SelfGraph MCP streamable HTTP transport |
| The citation graph as a file | `niyam graph export` | HydraDB HTTP NDJSON streaming |
| Health of the graph and the database | `GET /health`, `niyam trust readiness` | HydraDB `/readyz` and `/metrics`, SelfGraph readiness lint |

Details: [docs/API.md](docs/API.md), [docs/HYDRADB.md](docs/HYDRADB.md), [docs/CENTRALITY.md](docs/CENTRALITY.md), [docs/TRUST.md](docs/TRUST.md), [docs/GRAPH.md](docs/GRAPH.md).

### Web app

```bash
make web        # build web/ once; `make api` then serves it at http://localhost:8080
make web-dev    # or: hot reload on http://localhost:5180, next to `make api`
```

The web app asks questions and shows the answer beside the rules it cites, with the citation that joins them. Each answer shows the HydraDB reads behind it, the walk's decisions, the answer check and an audit memo export; each rule page offers a change impact report. The Insight page ranks keystone and bridge rules. It also opens any rule with what it cites and what cites it, lists amendments, and shows the benchmark. The home page draws the whole corpus: 13,015 passages and 14,134 citations. The app calls the API under `/api`. With the API stopped, the recorded test-set answers still open. `make web-data` rebuilds its data files (graph, benchmark, examples) from `data/` and `results/`.

## How it works

1. **Text to graph.** Each passage becomes a node. SelfGraph writes the document hierarchy (`PART_OF`), every resolved citation (`REFERS_TO`, with the citing phrase kept as evidence) and defined terms (`DEFINES`, `USES_TERM`) into HydraDB.
2. **Seed.** Keyword search finds passages that look like the question.
3. **Walk.** From each seed, follow `REFERS_TO` edges in HydraDB to the rules it depends on.
4. **Answer.** The model answers from the seed passages and the cited passages, and returns the path and the quoted sources.
5. **Facts that change.** A new circular supersedes an older rule. The graph keeps both versions, returns the text of a rule as of any date and lists what changed. `/ask` itself answers from the current corpus; dated text is read through the history routes.

## Layout

```
src/niyam/data       pinned benchmark download and loaders
src/niyam/graph      citation resolver, SelfGraph schema, HydraDB build, graph retriever
src/niyam/retrieve   BM25, vector RAG baseline, hybrid
src/niyam/answer     LLM client, answer prompt, judge
src/niyam/eval       metrics, runner, report
src/niyam/api        HTTP API
src/niyam/i18n       Indian-language questions and answers (Sarvam)
src/niyam/temporal   versions, as-of queries, what changed, replay
src/niyam/trust      evidence, reviewed citations, obligations, answer checks
web/                 the web app (Vite, React, shadcn/ui)
```

## Licence

Apache-2.0. The ADGM regulations and the ObliQA-XRef benchmark belong to their owners and are downloaded from the benchmark's own hosting, not redistributed here.
