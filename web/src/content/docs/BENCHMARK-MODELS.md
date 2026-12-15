# Answer accuracy with a second answer model

The published answer benchmark ([BENCHMARK.md](BENCHMARK.md)) uses one answer model, `claude-haiku-5-5`. This page checks whether the graph's lead over vector RAG holds when a stronger model, `claude-sonnet-5-5`, writes the answers. Retrieval, the answer prompt, the judge prompt and the judge model (`claude-sonnet-5-5`) are unchanged. Nothing was tuned for this run.

## What was run

```
NIYAM_LLM_BACKEND=claude-cli NIYAM_ANSWER_MODEL=claude-sonnet-5-5 NIYAM_JUDGE_MODEL=claude-sonnet-5-5 \
  uv run niyam eval run --split test --retrievers graph_adaptive,vector --tag test-answers-sonnet
NIYAM_LLM_BACKEND=claude-cli NIYAM_ANSWER_MODEL=claude-sonnet-5-5 NIYAM_JUDGE_MODEL=claude-sonnet-5-5 \
  uv run niyam eval run --split test --retrievers hybrid,graph --tag test-answers-sonnet
```

Split: ObliQA-XRef test, 502 questions. Pipelines: vector, hybrid, graph and graph_adaptive. Prompt hashes: answer `deee34108274`, judge `d46360e6eb70`, the same as the published haiku runs. The run was done in parts (vector and graph_adaptive first, in two steps, then hybrid and graph) and the runner resumed from the saved records under the same tag. The summary written by the runner is [results/test-answers-sonnet.json](../results/test-answers-sonnet.json).

**Result.** The ranking of the pipelines is the same with both answer models, and the graph's lead holds with the stronger one. With sonnet answers, graph scores 94.0% and graph_adaptive 93.4%, against 82.5% for hybrid and 74.9% for vector. Graph beats vector by 19.1 points (109 questions won, 13 lost, p = 4.7e-20) and hybrid by 11.6 points (71 won, 13 lost, p = 7.9e-11). With haiku answers the same gaps are 18.9 and 13.1 points. Sonnet raises every pipeline by 5 to 7 points, so the retrieval change is worth more than the model change. Retrieval scores in this run match the published runs (Both@10: vector 72.3%, hybrid 79.7%, graph 96.4%, graph_adaptive 95.4%).

## Accuracy on the ObliQA-XRef test split

| Pipeline | haiku answers | sonnet answers | Mean answer input tokens (haiku / sonnet) | Questions |
| --- | ---: | ---: | ---: | ---: |
| vector | 69.9% (65.7 to 73.9) | 74.9% (70.9 to 78.7) | 3527 / 3429 | 502 |
| hybrid | 75.7% (71.9 to 79.3) | 82.5% (79.1 to 85.7) | 3520 / 3499 | 502 |
| graph | 88.8% (86.1 to 91.4) | 94.0% (91.8 to 96.0) | 3912 / 3861 | 502 |
| graph_adaptive | 87.1% (84.1 to 89.8) | 93.4% (91.2 to 95.4) | 3686 / 3665 | 502 |

In brackets: 95% bootstrap interval over questions (the project's `bootstrap_ci`). The haiku column is recomputed from the per-question records of the published runs and matches [results/test-answers.json](../results/test-answers.json) (vector, hybrid, graph) and [results/test-answers-adaptive.json](../results/test-answers-adaptive.json) (graph_adaptive). Token counts are reported by the Claude CLI and include the CLI's own prompt overhead, not only the retrieved passages and the question.

## Paired comparisons

Exact McNemar test over the questions both sides completed (`niyam.eval.metrics.mcnemar`). Wins are questions the second pipeline or model got right and the first got wrong.

| Answer model | First | Second | Questions | Wins | Losses | Difference (95% interval) | p |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| sonnet | vector | hybrid | 502 | 56 | 18 | +7.6 pts (+4.4 to +11.0) | 1.1e-05 |
| sonnet | vector | graph | 502 | 109 | 13 | +19.1 pts (+15.1 to +23.3) | 4.7e-20 |
| sonnet | vector | graph_adaptive | 502 | 108 | 15 | +18.5 pts (+14.5 to +22.5) | 1.5e-18 |
| sonnet | hybrid | graph | 502 | 71 | 13 | +11.6 pts (+8.2 to +14.9) | 7.9e-11 |
| sonnet | hybrid | graph_adaptive | 502 | 68 | 13 | +11.0 pts (+7.6 to +14.3) | 3.8e-10 |
| haiku | vector | hybrid | 502 | 58 | 29 | +5.8 pts (+2.2 to +9.6) | 0.0025 |
| haiku | vector | graph | 502 | 114 | 19 | +18.9 pts (+14.7 to +23.3) | 1.1e-17 |
| haiku | vector | graph_adaptive | 502 | 113 | 27 | +17.1 pts (+12.7 to +21.7) | 1e-13 |
| haiku | hybrid | graph | 502 | 87 | 21 | +13.1 pts (+9.4 to +16.9) | 9.9e-11 |
| haiku | hybrid | graph_adaptive | 502 | 81 | 24 | +11.4 pts (+7.4 to +15.3) | 2.1e-08 |
| haiku->sonnet | vector | vector | 502 | 34 | 9 | +5.0 pts (+2.6 to +7.6) | 0.00017 |
| haiku->sonnet | hybrid | hybrid | 502 | 41 | 7 | +6.8 pts (+4.2 to +9.4) | 6.2e-07 |
| haiku->sonnet | graph | graph | 502 | 33 | 7 | +5.2 pts (+2.8 to +7.8) | 4.2e-05 |
| haiku->sonnet | graph_adaptive | graph_adaptive | 502 | 42 | 10 | +6.4 pts (+3.8 to +9.2) | 9.1e-06 |

The `haiku->sonnet` rows compare the same pipeline with the two answer models.

## Note on the first cut

An earlier version of this page covered only vector and graph_adaptive on the first 160 questions. There, sonnet scored 74.4% with vector and 93.8% with graph_adaptive (36 won, 5 lost, +19.4 pts). The full-split numbers above replace it.

## Caveats

- One run per model. Model output is not fully deterministic, so a rerun can move single questions.
- Both runs used the Claude CLI backend, not the API. Token counts include CLI overhead.
- The judge is `claude-sonnet-5-5`, the same model that wrote the sonnet answers. A judge may favour answers written by its own model. This affects all pipelines in the sonnet run alike, so the rows that compare pipelines are less exposed than the haiku against sonnet rows.
- Two answer models, both from one provider.
