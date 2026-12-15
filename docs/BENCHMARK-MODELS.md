# Answer accuracy with a second answer model

The published answer benchmark ([BENCHMARK.md](BENCHMARK.md)) uses one answer model, `claude-haiku-5-5`. This page checks whether the graph's lead over vector RAG holds when a stronger model, `claude-sonnet-5-5`, writes the answers. Retrieval, the answer prompt, the judge prompt and the judge model (`claude-sonnet-5-5`) are unchanged. Nothing was tuned for this run.

## What was run

```
NIYAM_LLM_BACKEND=claude-cli NIYAM_ANSWER_MODEL=claude-sonnet-5-5 NIYAM_JUDGE_MODEL=claude-sonnet-5-5 \
  uv run niyam eval run --split test --retrievers vector,graph_adaptive --tag test-answers-sonnet --limit 160
```

Split: ObliQA-XRef test. Prompt hashes: answer `deee34108274`, judge `d46360e6eb70`, the same as the published haiku run. The summary written by the runner is [results/test-answers-sonnet.json](../results/test-answers-sonnet.json).

**Coverage.** The plan was all 502 test questions for vector, hybrid, graph and graph_adaptive. There was not enough time before the deadline. The sonnet run covers the first 160 test questions (in split order) for vector and graph_adaptive only. Hybrid and graph were not run with sonnet. All numbers below for both models are computed on the same 160 questions, so the comparison is paired.

**Result.** On these 160 questions the graph's lead over vector holds with the stronger answer model: graph_adaptive beats vector by 19.4 points with sonnet answers (36 questions won, 5 lost, p = 7.8e-07), against 16.9 points with haiku answers on the same questions. Sonnet raises both pipelines, and the better retrieval still matters more than the better answer model.

## Accuracy on the same 160 questions

| Pipeline | haiku answers | sonnet answers | Mean answer input tokens (sonnet) |
| --- | ---: | ---: | ---: |
| vector | 68.8% (61.3 to 75.6) | 74.4% (67.5 to 81.2) | 3351 |
| graph_adaptive | 85.6% (80.0 to 90.6) | 93.8% (90.0 to 97.5) | 3659 |

In brackets: 95% bootstrap interval over questions (the project's `bootstrap_ci`). Token counts are reported by the Claude CLI and include the CLI's own prompt overhead, not only the retrieved passages and the question.

For reference, the published haiku numbers on all 502 questions:

| Pipeline | haiku, all 502 |
| --- | ---: |
| vector | 69.9% (65.7 to 73.9) |
| hybrid | 75.7% (71.9 to 79.3) |
| graph | 88.8% (86.1 to 91.4) |
| graph_adaptive | 87.1% (84.1 to 89.8) |

Sources: [results/test-answers.json](../results/test-answers.json) and [results/test-answers-adaptive.json](../results/test-answers-adaptive.json).

## Paired comparisons

Exact McNemar test on the questions where the two pipelines disagree (`niyam.eval.metrics.mcnemar`). Wins are questions the second pipeline got right and the first got wrong.

| Answer model | First | Second | Wins | Losses | Difference (95% interval) | p |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| sonnet | vector | graph_adaptive | 36 | 5 | +19.4 pts (+12.5 to +26.9) | 7.8e-07 |
| haiku | vector | graph_adaptive | 36 | 9 | +16.9 pts (+9.4 to +24.4) | 6.6e-05 |
| haiku->sonnet | vector | vector | 15 | 6 | +5.6 pts (+0.0 to +11.2) | 0.078 |
| haiku->sonnet | graph_adaptive | graph_adaptive | 17 | 4 | +8.1 pts (+3.1 to +13.8) | 0.0072 |

The `haiku->sonnet` rows compare the same pipeline with the two answer models.

## Caveats

- Partial run: 160 of 502 questions, 2 of 4 planned pipelines. The first questions in split order are not a random sample, so the subset numbers can differ from a full run.
- One run per model. Model output is not fully deterministic, so a rerun can move single questions.
- Both runs used the Claude CLI backend, not the API. Costs and token counts include CLI overhead.
- The judge is `claude-sonnet-5-5`, the same model that wrote the sonnet answers. A judge may favour answers written by its own model. This affects all pipelines in the sonnet run alike, so the paired pipeline comparisons are less exposed than the haiku-against-sonnet rows.
- Only two answer models from one provider were tried.
