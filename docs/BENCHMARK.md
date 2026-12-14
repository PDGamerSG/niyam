# ObliQA-XRef | ADGM | test

Run [`test-retrieval`](../results/test-retrieval.json) covers 502 questions and 13,015 passages. Reference answers are synthetic and validated by the benchmark authors' pipeline.

Retrieval only. Answer accuracy, answer cost and total latency were not measured.

## Results per question

Brackets give 95% percentile bootstrap intervals over questions (2,000 samples, seed 13). Cost is the mean answer call cost in USD. Total time adds retrieval and answer latency. Both exclude grading, queue time and index construction.

| Pipeline | Accuracy | Both@10 | Recall@10 | USD | Retrieval p50 ms | Retrieval p95 ms | Total p50 ms | Total p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vector | n/a | 0.723 [0.681, 0.763] | 0.856 [0.834, 0.877] | n/a | 45.44 [43.98, 47.20] | 105.00 [91.58, 115.84] | n/a | n/a |
| bm25 | n/a | 0.741 [0.703, 0.777] | 0.867 [0.847, 0.885] | n/a | 0.48 [0.47, 0.48] | 0.67 [0.64, 0.72] | n/a | n/a |
| hybrid | n/a | 0.797 [0.761, 0.833] | 0.896 [0.878, 0.915] | n/a | 60.97 [59.54, 64.02] | 156.28 [138.90, 192.05] | n/a | n/a |

## Matched controls

Each comparison adds the graph walk to the same seeds. Wins and losses count questions where only one pipeline succeeded. The difference is walk minus control. The p-value is from an exact two-sided McNemar test on paired questions.

`hybrid` vs `graph_hybrid` needs both pipelines in the same run.

`bm25` vs `graph` needs both pipelines in the same run.

## Evidence pairs

Recall@10 is the fraction of the gold pair found. Both@10 requires both passages. PairMRR averages the reciprocal of the later rank in the returned list, with zero for an incomplete pair. MAP and nDCG use binary relevance.

| Pipeline | Both@10 | SRC-only@10 | TGT-only@10 | Neither@10 | PairMRR | MAP@10 | nDCG@10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| vector | 0.723 | 0.151 | 0.114 | 0.012 | 0.238 | 0.675 | 0.771 |
| bm25 | 0.741 | 0.131 | 0.120 | 0.008 | 0.254 | 0.695 | 0.786 |
| hybrid | 0.797 | 0.108 | 0.092 | 0.004 | 0.276 | 0.726 | 0.814 |

## Method

| Method | Pipeline | N | Accuracy | Both@10 | Recall@10 |
| --- | --- | --- | --- | --- | --- |
| DPEL | vector | 173 | n/a | 0.763 | 0.876 |
| SCHEMA | vector | 329 | n/a | 0.702 | 0.845 |
| DPEL | bm25 | 173 | n/a | 0.746 | 0.870 |
| SCHEMA | bm25 | 329 | n/a | 0.739 | 0.865 |
| DPEL | hybrid | 173 | n/a | 0.815 | 0.905 |
| SCHEMA | hybrid | 329 | n/a | 0.787 | 0.892 |

## Difficulty tier

| Difficulty tier | Pipeline | N | Accuracy | Both@10 | Recall@10 |
| --- | --- | --- | --- | --- | --- |
| challenging | vector | 291 | n/a | 0.725 | 0.856 |
| retrievable | vector | 211 | n/a | 0.720 | 0.855 |
| challenging | bm25 | 291 | n/a | 0.732 | 0.863 |
| retrievable | bm25 | 211 | n/a | 0.754 | 0.872 |
| challenging | hybrid | 291 | n/a | 0.790 | 0.892 |
| retrievable | hybrid | 211 | n/a | 0.806 | 0.903 |

## Published ADGM Both@10

The [benchmark authors](https://github.com/RegNLP/ObliQA-XRef) expanded retrieval using their own resolved links. Niyam extracts links from corpus text alone. These published values are separate from the measurements above.

| Retriever | DPEL | SCHEMA |
| --- | --- | --- |
| bm25 | 0.601 | 0.632 |
| ft_e5 | 0.746 | 0.711 |
| rrf_bm25_e5 | 0.780 | 0.784 |
| bm25_xref_expand | 0.844 | 0.851 |
| rrf_xref_expand | 0.879 | 0.894 |

## Protocol

Choose settings on dev only and report on the official test split. Each pipeline searches the same passage text and returns up to 10 passages per question. Retrieval runs sequentially. Answer runs share one answerer, model and prompt. The benchmark pairs are used only for scoring.

Vector search ranks by exact cosine similarity with `BAAI/bge-base-en-v1.5`. English BGE queries use the retrieval instruction. Each passage gets one vector. The default BGE model truncates inputs at 512 tokens, including the longest ADGM passage (152,049 characters before text cleanup). Hybrid uses reciprocal rank fusion of BM25 and vector search (100 candidates each, rank constant 60).

## How to reproduce

Run `make setup` with Python 3.12. For the full answer benchmark, configure an [answer backend](ANSWERING.md), start Docker and run `make eval`. The following commands reproduce this report from the project root.

```sh
export NIYAM_CORPUS=adgm NIYAM_TOP_K=10
export NIYAM_EMBED_MODEL='BAAI/bge-base-en-v1.5'
make data
uv run niyam index build
uv run niyam eval run --split test --tag test-retrieval --no-answers --retrievers vector,bm25,hybrid
uv run niyam eval report --tag test-retrieval
```

Completed questions resume from `results/runs/test-retrieval/`. Use a fresh tag to remeasure latency or after changing retrieval code or prompts. Timing varies by host.
