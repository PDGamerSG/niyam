# Contracts between modules

All pipelines share the types in `src/niyam/types.py`. Do not change that file without changing every user of it.

| Package | Owns | Exposes |
|---|---|---|
| `niyam.data` | download, loaders | `load_corpus`, `load_items`, `load_qrels` |
| `niyam.retrieve` | BM25, dense index, vector RAG, hybrid | factories named in `retrieve/registry.py` |
| `niyam.graph` | citation resolver, SelfGraph schema, HydraDB build, graph retriever | `build_graph_retriever(passages)`, `build_graph_hybrid_retriever(passages)`, `graph.cli:app` |
| `niyam.answer` | LLM client, answer prompt, judge | `LLMClient`, `ClaudeAnswerer`, `ClaudeJudge` |
| `niyam.eval` | metrics, runner, report | `eval.cli:app` |
| `niyam.api` | HTTP API | `api.app:app` |
| `niyam.i18n` | Sarvam translation | `Translator` |
| `niyam.temporal` | versions, as-of, diff | `RuleHistory` |

## Rules

- A retriever returns at most `k` passages. The evaluation always calls it with `k = 10`.
- A passage reached by a graph walk has `origin` set to the relation name and a non-empty `path`.
- Nothing is tuned on the test split. Tune on dev.
- Unit tests run without a database, a network or a key. Tests that need them are marked `live`.
- The answer prompt is the same for every pipeline. Paths may be shown to the model only as extra labels on passages it already receives.
