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
