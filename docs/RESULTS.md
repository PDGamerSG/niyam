# Benchmark results

[ObliQA-XRef](https://huggingface.co/datasets/RegNLP/ObliQA-XRef) (RegNLP) is a public benchmark for citation-dependent regulatory question answering. Every question is anchored in a real source-to-target cross-reference between two passages of the Abu Dhabi Global Market (ADGM) financial regulations. The benchmark's judge marked the citing passage alone as insufficient for all 502 test questions, and the cited passage alone as insufficient for 480 of them.

| | |
|---|---|
| Documents | 40 ADGM regulatory documents, 13,015 passages |
| Official split | train 3,993, dev 497, **test 502** |
| Gold | reference answer and the source and target passage for every question |
| Reported on | the official test split only; settings are tuned on dev |

Every pipeline reads the same 13,015 passages, returns the same number of passages (10) and uses the same answer model and prompt. Settings were chosen on dev; test was run afterwards.

## Results on the official test split (502 questions)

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

Full tables with confidence intervals, pair diagnostics and breakdowns: [docs/BENCHMARK.md](BENCHMARK.md). The benchmark's reference answers are synthetic, not written by lawyers. Its judge marks every test answer as supported by the two passages; its separate, optional answer-validation stage is not marked as passed for the test rows.

## Other questions on the same corpus, and the adaptive walk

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

Method and full tables: [docs/ADAPTIVE.md](ADAPTIVE.md), [docs/BENCHMARK-GENERAL.md](BENCHMARK-GENERAL.md). Answer accuracy for the adaptive walk is in the next section.

## Answer accuracy, cost and latency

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

Every pipeline sends the same number of passages in the same prompt, so cost per question is the same to within a few percent. The graph walk adds 25 ms of retrieval at the median and no model call. The accuracy run itself went through a command-line model backend whose per-call overhead makes its cost and latency columns unrepresentative; [docs/BENCHMARK.md](BENCHMARK.md) explains which number came from where.
