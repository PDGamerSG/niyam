# Niyam

**Compliance answers that follow the cross-references.**

Financial regulation is written as a web of rules that point at each other. "Subject to Rule 19.17.1", "as defined in Section 102(2)", "except where Chapter 4 applies". The passage that looks like the answer is often only half of it; the other half sits in the rule it cites. Vector search finds the first half. Niyam builds the regulation as a graph in [HydraDB](https://github.com/hydra-db/hydradb) with [SelfGraph](https://github.com/hydra-db/selfgraph), walks the citation, and answers with both rules, the path between them and the quoted source.

*Niyam* (नियम) is the Hindi word for rule.

## Who it is for

Compliance officers, regulatory lawyers and risk teams at banks, fintechs and asset managers. They answer questions like "may the customer still claim a refund after the deadline?" every day, and each wrong answer is a regulatory finding. See [docs/PLAN.md](docs/PLAN.md) for the market, the product plan and the research behind this choice.

## Benchmark

[ObliQA-XRef](https://huggingface.co/datasets/RegNLP/ObliQA-XRef) (RegNLP) is a public benchmark for citation-dependent regulatory question answering. Every question is anchored in a real source-to-target cross-reference between two passages of the Abu Dhabi Global Market (ADGM) financial regulations: the source passage alone cannot answer it, and the cited passage supplies the missing part.

| | |
|---|---|
| Documents | 40 ADGM regulatory documents, 13,015 passages |
| Official split | train 3,993, dev 497, **test 502** |
| Gold | reference answer and the source and target passage for every question |
| Reported on | the official test split only; settings are tuned on dev |

Every pipeline reads the same 13,015 passages, returns the same number of passages (10) and uses the same answer model and prompt. Settings were chosen on dev; test was run afterwards.

### Results on the official test split (502 questions)

Both@10 is the share of questions where both the citing rule and the cited rule are in the top 10. A citation-dependent question cannot be answered completely without both.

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

Full tables with confidence intervals, pair diagnostics and breakdowns: [docs/BENCHMARK.md](docs/BENCHMARK.md). The benchmark's reference answers are synthetic and validated by its authors' pipeline, not written by lawyers.

**Answer accuracy, cost and latency per question.** `make eval` also answers every question with `claude-haiku-5-5` and grades it against the reference answer with `claude-sonnet-5-5`, recording tokens, cost and latency per question. That run is not complete yet for all five pipelines, so no answer-accuracy comparison is claimed here.

## Run it

```bash
make setup      # Python 3.12 virtualenv
cp .env.example .env   # add ANTHROPIC_API_KEY
make eval       # downloads the data, starts HydraDB, builds the graph, reruns every number
```

`make eval-smoke` runs 25 questions first. `make api` serves the HTTP API. `make test` runs the unit tests without a database or a key.

## How it works

1. **Text to graph.** Each passage becomes a node. SelfGraph writes the document hierarchy (`PART_OF`), every resolved citation (`REFERS_TO`, with the citing phrase kept as evidence) and defined terms (`DEFINES`, `USES_TERM`) into HydraDB.
2. **Seed.** Keyword search finds passages that look like the question.
3. **Walk.** From each seed, follow `REFERS_TO` edges in HydraDB to the rules it depends on.
4. **Answer.** The model answers from the seed passages and the cited passages, and returns the path and the quoted sources.
5. **Facts that change.** A new circular supersedes an older rule. The graph keeps both versions, answers as of any date and lists what changed.

## Layout

```
src/niyam/data       pinned benchmark download and loaders
src/niyam/graph      citation resolver, SelfGraph schema, HydraDB build, graph retriever
src/niyam/retrieve   BM25, vector RAG baseline, hybrid
src/niyam/answer     LLM client, answer prompt, judge
src/niyam/eval       metrics, runner, report
src/niyam/api        HTTP API
src/niyam/i18n       Indian-language questions and answers (Sarvam)
src/niyam/temporal   versions, as-of queries, what changed
```

## Licence

Apache-2.0. The ADGM regulations and the ObliQA-XRef benchmark belong to their owners and are downloaded from the benchmark's own hosting, not redistributed here.
