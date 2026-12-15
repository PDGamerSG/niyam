# ObliQA-XRef | ADGM | test

Run [`test-answers`](../results/test-answers.json) covers 502 questions and 13,015 passages. Reference answers are synthetic, not written by lawyers. The benchmark's judge marks each test answer as supported by its two passages.

Every pipeline used `claude-haiku-5-5` with the same prompt. The judge `claude-sonnet-5-5` compared answers with the references. Prompt hashes are `deee34108274` for answers and `d46360e6eb70` for grading.

## Results per question

Brackets give 95% percentile bootstrap intervals over questions (2,000 samples, seed 13). Cost is the mean answer call cost in USD. Total time adds retrieval and answer latency. Both exclude grading, queue time and index construction.

| Pipeline | Accuracy | Both@10 | Recall@10 | USD | Retrieval p50 ms | Retrieval p95 ms | Total p50 ms | Total p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vector | 0.699 [0.657, 0.739] | 0.723 [0.681, 0.763] | 0.856 [0.834, 0.877] | 0.001519 [0.001470, 0.001572] | 42.20 [40.91, 43.86] | 94.47 [80.78, 100.45] | 11289.11 [10923.33, 11778.34] | 19746.53 [18706.92, 20674.73] |
| bm25 | 0.733 [0.693, 0.769] | 0.741 [0.703, 0.777] | 0.867 [0.847, 0.885] | 0.001470 [0.001420, 0.001518] | 0.61 [0.58, 0.63] | 1.15 [1.07, 1.23] | 11129.94 [10698.68, 11540.60] | 18456.23 [17733.32, 19569.33] |
| hybrid | 0.757 [0.719, 0.793] | 0.797 [0.761, 0.833] | 0.896 [0.878, 0.915] | 0.001537 [0.001485, 0.001587] | 42.93 [42.00, 43.77] | 79.44 [72.60, 91.41] | 11630.39 [11180.25, 12268.62] | 19647.15 [18712.41, 21641.44] |
| graph | 0.888 [0.861, 0.914] | 0.964 [0.946, 0.980] | 0.979 [0.968, 0.988] | 0.001597 [0.001541, 0.001654] | 25.61 [24.58, 26.45] | 42.80 [39.54, 46.03] | 11726.53 [11260.28, 12295.47] | 20501.13 [19152.28, 22826.18] |
| graph_hybrid | 0.886 [0.857, 0.912] | 0.974 [0.960, 0.988] | 0.986 [0.978, 0.993] | 0.001599 [0.001545, 0.001654] | 70.51 [68.35, 72.63] | 150.30 [137.92, 172.93] | 11851.90 [11394.93, 12486.17] | 20202.54 [19348.29, 21448.99] |

| Pipeline | Judge cost for the run (USD) |
| --- | --- |
| vector | 2.377858 |
| bm25 | 2.284128 |
| hybrid | 2.447400 |
| graph | 2.662642 |
| graph_hybrid | 2.729338 |

## Matched controls

Each comparison adds the graph walk to the same seeds. Wins and losses count questions where only one pipeline succeeded. The difference is walk minus control. The p-value is from an exact two-sided McNemar test on paired questions.

| Control | Walk | Metric | N | Wins | Losses | Difference [95% CI] | p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hybrid | graph_hybrid | Both@10 | 502 | 92 | 3 | +0.177 [+0.143, +0.215] | 7.218e-24 |
| hybrid | graph_hybrid | accuracy | 502 | 88 | 23 | +0.129 [+0.090, +0.169] | 3.796e-10 |
| bm25 | graph | Both@10 | 502 | 114 | 2 | +0.223 [+0.187, +0.263] | 1.634e-31 |
| bm25 | graph | accuracy | 502 | 98 | 20 | +0.155 [+0.116, +0.195] | 1.535e-13 |

## Evidence pairs

Recall@10 is the fraction of the gold pair found. Both@10 requires both passages. PairMRR averages the reciprocal of the later rank in the returned list, with zero for an incomplete pair. MAP and nDCG use binary relevance.

| Pipeline | Both@10 | SRC-only@10 | TGT-only@10 | Neither@10 | PairMRR | MAP@10 | nDCG@10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| vector | 0.723 | 0.151 | 0.114 | 0.012 | 0.238 | 0.675 | 0.771 |
| bm25 | 0.741 | 0.131 | 0.120 | 0.008 | 0.254 | 0.695 | 0.786 |
| hybrid | 0.797 | 0.108 | 0.092 | 0.004 | 0.276 | 0.726 | 0.814 |
| graph | 0.964 | 0.006 | 0.024 | 0.006 | 0.315 | 0.756 | 0.848 |
| graph_hybrid | 0.974 | 0.006 | 0.018 | 0.002 | 0.325 | 0.776 | 0.864 |

## Method

| Method | Pipeline | N | Accuracy | Both@10 | Recall@10 |
| --- | --- | --- | --- | --- | --- |
| DPEL | vector | 173 | 0.705 | 0.763 | 0.876 |
| SCHEMA | vector | 329 | 0.696 | 0.702 | 0.845 |
| DPEL | bm25 | 173 | 0.734 | 0.746 | 0.870 |
| SCHEMA | bm25 | 329 | 0.733 | 0.739 | 0.865 |
| DPEL | hybrid | 173 | 0.757 | 0.815 | 0.905 |
| SCHEMA | hybrid | 329 | 0.757 | 0.787 | 0.892 |
| DPEL | graph | 173 | 0.890 | 0.977 | 0.983 |
| SCHEMA | graph | 329 | 0.888 | 0.957 | 0.977 |
| DPEL | graph_hybrid | 173 | 0.890 | 0.988 | 0.991 |
| SCHEMA | graph_hybrid | 329 | 0.884 | 0.967 | 0.983 |

## Difficulty tier

| Difficulty tier | Pipeline | N | Accuracy | Both@10 | Recall@10 |
| --- | --- | --- | --- | --- | --- |
| challenging | vector | 291 | 0.708 | 0.725 | 0.856 |
| retrievable | vector | 211 | 0.687 | 0.720 | 0.855 |
| challenging | bm25 | 291 | 0.725 | 0.732 | 0.863 |
| retrievable | bm25 | 211 | 0.744 | 0.754 | 0.872 |
| challenging | hybrid | 291 | 0.735 | 0.790 | 0.892 |
| retrievable | hybrid | 211 | 0.787 | 0.806 | 0.903 |
| challenging | graph | 291 | 0.890 | 0.966 | 0.978 |
| retrievable | graph | 211 | 0.886 | 0.962 | 0.981 |
| challenging | graph_hybrid | 291 | 0.887 | 0.969 | 0.983 |
| retrievable | graph_hybrid | 211 | 0.886 | 0.981 | 0.991 |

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
export NIYAM_ANSWER_MODEL='claude-haiku-5-5'
export NIYAM_JUDGE_MODEL='claude-sonnet-5-5'
export NIYAM_CORPUS=adgm NIYAM_TOP_K=10
export NIYAM_EMBED_MODEL='BAAI/bge-base-en-v1.5'
make data
make graph
uv run niyam index build
uv run niyam eval run --split test --tag test-answers --retrievers vector,bm25,hybrid,graph,graph_hybrid
uv run niyam eval report --tag test-answers
```

Completed questions resume from `results/runs/test-answers/`. Use a fresh tag to remeasure latency or after changing retrieval code or prompts. Timing varies by host.

`make eval` runs every published run from scratch into `results/rerun/` (set `EVAL_DIR` to change it), leaves the committed files in `results/` as they are, and prints each committed number next to the rerun number. `make eval LIMIT=25` sends the first 25 questions of each split through the same path.

## Notes on this run

**Model backend.** The answers and the judgements in this run were made through the Claude Code command-line backend (`NIYAM_LLM_BACKEND=claude-cli`), with the same answer model (`claude-haiku-5-5`), prompt and passage budget for every pipeline. So the accuracy comparison is like for like.

**Cost and latency in the tables above are not what the product costs.** The command-line client adds its own tokens to every call and starts a process per call. Its mean call here is about 4,400 to 6,400 input tokens and 11 seconds. The cost column is computed from those token counts at list prices; nothing was billed per token for this run.

**Measured through the Anthropic API instead**, same model and prompt, hybrid pipeline, all 502 test questions:

| Measure | Value |
|---|---:|
| Answer cost per question | $0.00067 |
| Input / output tokens per question | 2,930 / 759 |
| Total latency per question, p50 | 4.0 s |
| Total latency per question, p95 | 6.6 s |
| Judge cost for the 502 answers (`claude-sonnet-5-5`) | $2.22 |

The other pipelines send the same number of passages in the same prompt, so their API cost per question is close to this figure; the 25-question API run measured $0.00066 to $0.00073 across the five. The graph pipelines add 25 ms (graph) and 71 ms (graph with hybrid seeds) of retrieval at the median, and no model call.

Answer accuracy for the hybrid pipeline was 82.1% through the API and 75.7% through the command-line backend. The two backends differ in thinking settings, so accuracy is compared only within one backend. All five pipelines above ran on the same one.

**Graph state.** After this run the graph was upgraded in place to carry an evidence record on every citation edge. The edge set did not change, and a retrieval rerun on the test split returned the same Both@10 and Recall@10 for all five pipelines.

## Adaptive walk

Added by hand from [`test-answers-adaptive`](../results/test-answers-adaptive.json); `niyam eval report` regenerates only the sections above. The run used the same answer model (`claude-haiku-5-5`), answer prompt (`deee34108274`), judge (`claude-sonnet-5-5`), judge prompt (`d46360e6eb70`) and command-line backend as the run above, on the same 502 test questions. The adaptive scorers were fitted on the dev splits only ([ADAPTIVE.md](ADAPTIVE.md)). Retrieval latency is not reported: other jobs were reading the same HydraDB node during the run.

| Pipeline | Accuracy | Both@10 | Recall@10 |
| --- | --- | --- | --- |
| graph | 0.888 [0.861, 0.914] | 0.964 [0.946, 0.980] | 0.979 [0.968, 0.988] |
| graph_hybrid | 0.886 [0.857, 0.912] | 0.974 [0.960, 0.988] | 0.986 [0.978, 0.993] |
| graph_adaptive | 0.871 [0.841, 0.898] | 0.954 [0.934, 0.972] | 0.976 [0.966, 0.985] |
| graph_hybrid_adaptive | 0.876 [0.847, 0.906] | 0.962 [0.944, 0.978] | 0.980 [0.970, 0.988] |
| graph_hybrid_adaptive_vec | 0.900 [0.874, 0.926] | 0.966 [0.950, 0.980] | 0.982 [0.972, 0.990] |

Paired on the same questions, exact two-sided McNemar test:

| Control | Walk | Metric | N | Wins | Losses | Difference [95% CI] | p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| bm25 | graph_adaptive | Both@10 | 502 | 108 | 1 | +0.213 [+0.179, +0.249] | 3.39e-31 |
| bm25 | graph_adaptive | accuracy | 502 | 92 | 23 | +0.137 [+0.100, +0.179] | 5.79e-11 |
| hybrid | graph_hybrid_adaptive | Both@10 | 502 | 83 | 0 | +0.165 [+0.133, +0.199] | 2.07e-25 |
| hybrid | graph_hybrid_adaptive | accuracy | 502 | 78 | 18 | +0.120 [+0.082, +0.155] | 4.45e-10 |
| graph | graph_adaptive | Both@10 | 502 | 7 | 12 | -0.010 [-0.028, +0.008] | 0.359 |
| graph | graph_adaptive | accuracy | 502 | 19 | 28 | -0.018 [-0.044, +0.010] | 0.243 |
| graph_hybrid | graph_hybrid_adaptive | Both@10 | 502 | 4 | 10 | -0.012 [-0.028, +0.002] | 0.18 |
| graph_hybrid | graph_hybrid_adaptive | accuracy | 502 | 23 | 28 | -0.010 [-0.036, +0.018] | 0.576 |
| hybrid | graph_hybrid_adaptive_vec | Both@10 | 502 | 85 | 0 | +0.169 [+0.137, +0.203] | 5.17e-26 |
| hybrid | graph_hybrid_adaptive_vec | accuracy | 502 | 85 | 13 | +0.143 [+0.108, +0.179] | 3.98e-14 |
| graph_hybrid | graph_hybrid_adaptive_vec | accuracy | 502 | 30 | 23 | +0.014 [-0.016, +0.044] | 0.41 |
| graph_hybrid_adaptive | graph_hybrid_adaptive_vec | accuracy | 502 | 26 | 14 | +0.024 [+0.000, +0.050] | 0.0807 |
| graph | graph_hybrid_adaptive_vec | accuracy | 502 | 28 | 22 | +0.012 [-0.016, +0.042] | 0.48 |

`graph_hybrid_adaptive_vec` (the hybrid-seeded adaptive walk whose scorer also reads vector similarity, fitted on dev) ran afterwards in its own run, [`test-answers-adaptive-vec`](../results/test-answers-adaptive-vec.json), with the same model, prompts, judge and backend. It has the highest accuracy of all pipelines, 90.0%, but its difference from the plain walk (+1.2 points, p = 0.48) is not significant. Its retrieval differs from `graph_hybrid_adaptive` on only 6 questions for Both@10, yet accuracy differs by 2.4 points; part of that gap is answer and judge variation between runs, which is not measured here.

On these citation-dependent questions the adaptive walk is 1 to 2 points below the plain walk, and the difference is not significant. It keeps most of the walk's gain over its own seeds. Its purpose is the general question sets, where the plain walk loses to keyword search ([BENCHMARK-GENERAL.md](BENCHMARK-GENERAL.md)). Each pipeline was answered and judged once, so run-to-run variation of the model is not measured.

```bash
uv run niyam eval run --split test --retrievers graph_adaptive,graph_hybrid_adaptive --tag test-answers-adaptive
uv run niyam eval run --split test --retrievers graph_hybrid_adaptive_vec --tag test-answers-adaptive-vec
```

## By rulebook

Added by hand from [`test-by-rulebook.json`](../results/test-by-rulebook.json), written by `scripts/export_compare.py` from the same answer run as the first table (no new model call). Questions are grouped by the rulebook of their citing passage; "Doc N" marks a document with no short name in the corpus. Answer accuracy:

| Rulebook | Questions | Vector RAG | BM25 | Hybrid | Graph | Graph, hybrid seeds |
|---|---:|---:|---:|---:|---:|---:|
| PRU | 116 | 66% | 69% | 68% | 85% | 84% |
| MKT | 107 | 79% | 81% | 84% | 87% | 90% |
| COBS | 70 | 76% | 71% | 80% | 89% | 86% |
| MIR | 30 | 73% | 77% | 77% | 93% | 93% |
| AML | 23 | 78% | 65% | 83% | 91% | 96% |
| FEES | 22 | 64% | 73% | 73% | 86% | 77% |
| Fund Passporting Rules | 20 | 40% | 75% | 70% | 100% | 95% |
| Doc 34 | 17 | 65% | 82% | 82% | 88% | 94% |
| Doc 19 | 16 | 69% | 88% | 81% | 88% | 94% |
| GPM | 14 | 86% | 86% | 86% | 100% | 100% |
| FUNDS | 10 | 80% | 80% | 70% | 90% | 90% |
| CMC | 10 | 80% | 100% | 100% | 100% | 100% |
| Doc 33 | 10 | 50% | 60% | 70% | 90% | 90% |
| Doc 29 | 6 | 0% | 17% | 17% | 83% | 83% |
| Confidentiality Policy | 5 | 80% | 40% | 80% | 80% | 80% |
| Guidance on Continuous Disclosure | 5 | 80% | 80% | 60% | 100% | 100% |
| Guidance on Mining | 4 | 0% | 25% | 0% | 100% | 100% |
| Doc 39 | 4 | 25% | 50% | 50% | 100% | 50% |
| IFR | 3 | 67% | 67% | 67% | 67% | 67% |
| PIN | 3 | 67% | 33% | 100% | 100% | 100% |
| CIB | 2 | 100% | 50% | 50% | 50% | 100% |
| Bank Recovery and Resolution Regulations | 2 | 100% | 100% | 100% | 100% | 100% |
| Doc 35 | 2 | 100% | 100% | 100% | 100% | 100% |
| GEN | 1 | 100% | 0% | 0% | 100% | 100% |

The graph pipeline has higher accuracy than vector RAG in 18 of the 24 rulebooks, the same in 5 and lower in 1 (CIB, 2 questions); against hybrid search it is higher in 17, the same in 7 and lower in none. 8 rulebooks have fewer than 5 questions, so one answer moves their percentage by 20 points or more: read the rows as a check that the gain is not confined to one rulebook, not as separate results.

Paired on the 502 questions, the graph answers 114 questions correctly that vector RAG gets wrong and loses 19; against hybrid, 87 and 21.

## Cost per question and per correct answer

The graph answered **446 of 502** questions correctly, compared with **351** for vector RAG.
At the benchmark's list prices, graph cost **5.1% more per question** and **17.3% less
per correct answer**. Each pipeline sent 10 passages. Their lengths varied, but the
mean cost per question stayed within 5.3% of vector RAG across all seven pipelines.
All four graph pipelines used more input tokens on average than vector RAG. Their lower
cost per correct answer came from answering more questions correctly.

| Pipeline | Correct | Accuracy | USD per question | vs vector | USD per correct answer | vs vector |
|---|---:|---:|---:|---:|---:|---:|
| vector | 351 | 69.9% | 0.001519 | baseline | 0.002173 | baseline |
| bm25 | 368 | 73.3% | 0.001470 | -3.3% | 0.002005 | -7.7% |
| hybrid | 380 | 75.7% | 0.001537 | +1.2% | 0.002031 | -6.5% |
| graph | 446 | 88.8% | 0.001597 | +5.1% | 0.001798 | -17.3% |
| graph_hybrid | 445 | 88.6% | 0.001599 | +5.3% | 0.001804 | -17.0% |
| graph_adaptive | 437 | 87.1% | 0.001527 | +0.5% | 0.001754 | -19.3% |
| graph_hybrid_adaptive | 440 | 87.6% | 0.001541 | +1.5% | 0.001759 | -19.1% |

We summed `answer.usage.cost_usd` over all 502 questions, including incorrect answers.
For cost per question we divided the total by 502. For cost per correct answer we
divided it by the number of answers the judge marked correct (`grade.correct`). The costs
use the [benchmark rates](../src/niyam/answer/pricing.py) of $0.10 per million input
tokens and $0.50 per million output tokens. The CLI run had no per-token bill.
Each percentage change is relative to the unrounded vector value.

The following counts and times cover the answer call, including CLI overhead.
They exclude retrieval and grading. Times are in seconds.

| Pipeline | Mean input | vs vector | Median input | Estimated mean prompt | Output mean / median | Time mean / median / p95 |
|---|---:|---:|---:|---:|---:|---:|
| vector | 3,526.5 | baseline | 3,266.0 | 2,936 | 2,333.4 / 2,156.5 | 11.94 / 11.25 / 19.69 |
| bm25 | 3,472.3 | -1.5% | 3,252.5 | 2,882 | 2,244.6 / 2,086.0 | 11.66 / 11.13 / 18.46 |
| hybrid | 3,520.3 | -0.2% | 3,360.0 | 2,930 | 2,370.5 / 2,248.0 | 12.07 / 11.57 / 19.59 |
| graph | 3,912.5 | +10.9% | 3,456.0 | 3,322 | 2,411.8 / 2,279.0 | 12.84 / 11.70 / 20.46 |
| graph_hybrid | 3,822.5 | +8.4% | 3,399.5 | 3,232 | 2,434.5 / 2,298.5 | 12.29 / 11.75 / 20.13 |
| graph_adaptive | 3,685.8 | +4.5% | 3,320.5 | 3,095 | 2,317.1 / 2,245.5 | 12.90 / 12.38 / 20.75 |
| graph_hybrid_adaptive | 3,765.5 | +6.8% | 3,393.0 | 3,175 | 2,329.9 / 2,200.5 | 12.66 / 12.28 / 20.16 |

The recorded input means range from 3,472 to 3,912 tokens, below the rough range
in the earlier run notes. The records contain no separate prompt token count, and
we had no matching offline tokenizer. We estimated CLI overhead from the
[separate hybrid API run](../results/test-answers.notes.md) on the same questions.
The hybrid CLI mean of 3,520.3 minus the API mean of 2,930 gives about **590 extra
input tokens per call**. We subtracted that constant from each pipeline's input
mean and median to estimate prompt size. Costs still use the recorded counts.
The API run averaged $0.00067 per hybrid question with different thinking settings.
The input adjustment alone cannot predict API cost or latency.

[Full results](../results/test-cost.json) include percentage changes for every metric.
With the recorded JSONL files in `results/runs/test-answers/` and
`results/runs/test-answers-adaptive/`, run `uv run python scripts/measure_cost.py`
to regenerate both JSON files offline. Use `--runs` and `--adaptive-runs` to point
to those directories in separate checkouts.
