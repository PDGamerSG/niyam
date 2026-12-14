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

Every pipeline reads the same 13,015 passages, gets the same number of passages (10) and uses the same answer model and prompt. Results, with cost and latency per question, are in [docs/BENCHMARK.md](docs/BENCHMARK.md) once `make eval` has run.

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
src/niyam/answer     answer prompt, LLM client, judge
src/niyam/eval       metrics, runner, report
src/niyam/api        HTTP API
src/niyam/i18n       Indian-language questions and answers (Sarvam)
src/niyam/temporal   versions, as-of queries, what changed
```

## Licence

Apache-2.0. The ADGM regulations and the ObliQA-XRef benchmark belong to their owners and are downloaded from the benchmark's own hosting, not redistributed here.
