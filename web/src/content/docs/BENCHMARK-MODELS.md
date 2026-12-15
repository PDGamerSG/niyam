# Answer accuracy with a second answer model

The published answer benchmark ([BENCHMARK.md](BENCHMARK.md)) uses one answer model, `claude-haiku-5-5`. This page checks whether the graph's lead over vector RAG holds when a stronger model, `claude-sonnet-5-5`, writes the answers. Retrieval, the answer prompt, the judge prompt and the judge model (`claude-sonnet-5-5`) are unchanged. Nothing was tuned for this run.

## What was run

```
NIYAM_LLM_BACKEND=claude-cli NIYAM_ANSWER_MODEL=claude-sonnet-5-5 NIYAM_JUDGE_MODEL=claude-sonnet-5-5 \
  uv run niyam eval run --split test --retrievers graph_adaptive,vector --tag test-answers-sonnet
```

Split: ObliQA-XRef test, 502 questions. Pipelines: vector and graph_adaptive. Hybrid and graph were not run with sonnet. Prompt hashes: answer `deee34108274`, judge `d46360e6eb70`, the same as the published haiku runs. The run was done in parts (first 160 questions, then the rest) and the runner resumed from the saved records. The summary written by the runner is [results/test-answers-sonnet.json](../results/test-answers-sonnet.json).

**Result.** The graph's lead over vector holds with the stronger answer model. With sonnet answers, graph_adaptive beats vector by 18.5 points (108 questions won, 15 lost, p = 1.5e-18). With haiku answers on the same questions the gap is 17.1 points. Sonnet raises both pipelines by 5 to 6 points, so the retrieval change is worth about three times the model change. Retrieval scores in this run match the published runs (Both@10: vector 72.3%, graph_adaptive 95.4%).

## Accuracy on all 502 test questions

| Pipeline | haiku answers | sonnet answers | Mean answer input tokens (haiku / sonnet) |
| --- | ---: | ---: | ---: |
| vector | 69.9% (65.7 to 73.9) | 74.9% (70.9 to 78.7) | 3527 / 3429 |
| graph_adaptive | 87.1% (84.1 to 89.8) | 93.4% (91.2 to 95.4) | 3686 / 3665 |

In brackets: 95% bootstrap interval over questions (the project's `bootstrap_ci`). The haiku column is recomputed from the per-question records of the published runs and matches [results/test-answers.json](../results/test-answers.json) (vector) and [results/test-answers-adaptive.json](../results/test-answers-adaptive.json) (graph_adaptive). Token counts are reported by the Claude CLI and include the CLI's own prompt overhead, not only the retrieved passages and the question.

## Paired comparisons

Exact McNemar test over the same 502 questions (`niyam.eval.metrics.mcnemar`). Wins are questions the second pipeline or model got right and the first got wrong.

| Answer model | First | Second | Wins | Losses | Difference (95% interval) | p |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| sonnet | vector | graph_adaptive | 108 | 15 | +18.5 pts (+14.5 to +22.5) | 1.5e-18 |
| haiku | vector | graph_adaptive | 113 | 27 | +17.1 pts (+12.7 to +21.7) | 1e-13 |
| haiku->sonnet | vector | vector | 34 | 9 | +5.0 pts (+2.6 to +7.6) | 0.00017 |
| haiku->sonnet | graph_adaptive | graph_adaptive | 42 | 10 | +6.4 pts (+3.8 to +9.2) | 9.1e-06 |

The `haiku->sonnet` rows compare the same pipeline with the two answer models.

## Note on the first cut

An earlier version of this page covered only the first 160 questions. There, sonnet scored 74.4% with vector and 93.8% with graph_adaptive (36 won, 5 lost, +19.4 pts). The full-split numbers above replace it.

## Caveats

- One run per model. Model output is not fully deterministic, so a rerun can move single questions.
- Both runs used the Claude CLI backend, not the API. Token counts include CLI overhead.
- The judge is `claude-sonnet-5-5`, the same model that wrote the sonnet answers. A judge may favour answers written by its own model. This affects both pipelines in the sonnet run alike, so the vector against graph_adaptive rows are less exposed than the haiku against sonnet rows.
- Two of the four planned pipelines (vector, graph_adaptive) and two answer models from one provider.
