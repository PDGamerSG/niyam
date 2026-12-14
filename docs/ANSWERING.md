# Answering and judging

Every retrieval pipeline (vector RAG, BM25, hybrid, graph) hands its `Retrieval` to the same answerer, with the same model and the same prompt. Every answer is graded by the same judge. The code is in `src/niyam/answer/`.

```python
from niyam.answer import build_answerer, build_judge

answerer = build_answerer()            # show_paths=False, as in the benchmark
judge = build_judge()
answer = answerer.answer(question, retrieval)              # -> Answer
grade = judge.grade(question, expected_answer, answer)     # -> Grade
```

`answer_with_meta()` and `grade_with_meta()` return the same objects plus facts the shared types have no field for: whether the call came from the cache, the backend, the cost the CLI reported, the raw model output and the judge label.

## The answer prompt

Files: `prompt.py`, `generate.py`.

The system prompt asks for a complete compliance answer that:

- uses only the given passages, with no outside knowledge and no invented rule numbers;
- states every obligation, condition, exception, time limit and deadline from every passage that bears on the question, and combines a passage with the rule it cites when both are given;
- cites passages by number, such as `[P2]`;
- starts with `INSUFFICIENT:` when the passages do not hold the answer. Such an answer has `abstained=True`.

The model replies with an `ANSWER:` line and a `CITED:` line. The parser takes citations from both, maps `[Pn]` back to passage ids, drops numbers that do not exist, and still works if the model leaves out either label or wraps them in markdown.

The user message holds the question and the passages, numbered `[P1]..[Pn]` in retrieval order, each with its document id and passage id (for example `[P2] document 3, passage 19.17.1`). The retriever's name is never shown.

**Paths.** With `show_paths=True` (used by the product API), a passage reached by a graph walk gets one extra line under its header, for example `cited by [P1] via 'Rule 19.17.1'`, built from `RetrievedPassage.path`. The benchmark runs with `show_paths=False`, so every pipeline sends the model exactly the same format. In both modes `Answer.paths` holds the walk steps behind the passages the answer cites.

**Long passages.** One passage in the corpus has 152,049 characters. Each passage is cut to 8,000 characters and all passages together to 48,000; every passage keeps at least 400. A cut passage ends with a note saying how many characters were left out. Only 16 of the 13,015 passages are longer than 8,000 characters.

**Settings.** Answer model `claude-haiku-5-5` (`NIYAM_ANSWER_MODEL`), at most 1,500 output tokens, effort `medium`. These models do not accept a temperature, so the most deterministic setting left is to turn thinking off, which the API backend does.

`ANSWER_PROMPT_HASH` is a short hash of the prompt text for reports.

## The judge

File: `judge.py`.

The judge compares the answer with the benchmark's reference answer. It sees the question, the reference answer and the answer text. It never sees which pipeline produced the answer, nor the retrieved passages. Passage markers such as `[P1]` are removed from the answer, and the benchmark's `[#SRC:...]` and `[#TGT:...]` markers are removed from the reference.

| Label | Meaning | Score | `correct` |
|---|---|---|---|
| correct | covers the essential requirements of the reference, including the part that comes from the cited rule, and contradicts nothing | 1.0 | True |
| partial | right direction, but misses an essential element (a condition, exception, deadline, or the requirement from the cited rule) | 0.5 | False |
| incorrect | wrong, contradicts the reference, does not answer, or abstains | 0.0 | False |

Wording, order and length do not matter, and extra statements are not penalised unless they contradict the reference. The judge replies with a JSON object (`rationale`, then `label`). If the reply cannot be read, the judge asks once more with a short reminder. If that also fails, the grade is 0.0 with the raw output in the rationale. An answer marked `abstained` is graded incorrect without a call, as the rubric says.

The whole judge prompt is the constant `JUDGE_PROMPT`. `JUDGE_PROMPT_HASH` (12 hex characters) identifies it in reports. Judge model `claude-sonnet-5-5` (`NIYAM_JUDGE_MODEL`), at most 400 output tokens, effort `medium`, thinking off.

The reference answers are synthetic, not written by lawyers. The benchmark's judge marks each test answer as supported by its two passages.

## Backends

File: `llm.py`. `LLMClient.complete(system, user, model, max_tokens, effort)` returns a `Completion` that unpacks as `(text, usage)`.

| Backend | Used when | How |
|---|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` is set | official Python SDK; `ANTHROPIC_BASE_URL` is honoured |
| `claude-cli` | no API key and `claude` is on PATH, or `NIYAM_LLM_BACKEND=claude-cli` | `claude -p --output-format json --model M --system-prompt S --tools "" --safe-mode ...`, prompt on stdin |

`NIYAM_LLM_BACKEND` (`anthropic` or `claude-cli`) forces a choice. `NIYAM_CLAUDE_BIN` points to another `claude` binary. With neither an API key nor the CLI, building the answerer or the judge raises `NoBackendError` with a message that says what to set.

The CLI backend runs in a temporary folder with `--safe-mode`, so no CLAUDE.md, plugins, hooks or MCP servers are loaded, and with no tools. It drops the env vars a parent Claude Code session sets for its children. It cannot turn thinking off, so its output token counts may include thinking. The CLI must be signed in; if it is not, the call fails at once with a clear error instead of retrying.

**Retries.** Rate limits, overloads, 5xx errors, timeouts and network errors are retried up to 6 attempts with exponential backoff and jitter (2 s, 4 s, 8 s, ... capped at 60 s). A server's `retry-after` wins when it is longer. Other errors fail at once. At most `NIYAM_LLM_CONCURRENCY` calls run at the same time per client.

**Cache.** Every result is stored under `NIYAM_CACHE_DIR/llm/`, keyed by a hash of the model, system prompt, user prompt, max tokens and effort. The key does not depend on the backend. A hit returns the original usage (tokens, cost, latency) with `completion.cached = True`, so a rerun reports the same numbers without paying again. Writes are atomic and two threads asking the same question pay once. Empty replies are not cached. `client.stats` counts live calls, cache hits, retries and cost.

## Cost accounting

File: `pricing.py`. Cost is computed from one price table in US dollars per million tokens:

| Model | Input | Output |
|---|---|---|
| claude-haiku-5-5 | 0.10 | 0.50 (0.50 / 2.50 above 100K input tokens) |
| claude-sonnet-5-5 | 2.00 | 10.00 |
| claude-opus-5-5 | 4.00 | 20.00 |

`NIYAM_LLM_PRICES` overrides or extends it, for example `NIYAM_LLM_PRICES='{"claude-haiku-5-5": {"input": 0.1, "output": 0.5}}'`. A model missing from the table costs 0 with a warning.

Input tokens include cache reads and cache writes, all billed at the input rate. The CLI also reports its own cost (`total_cost_usd`). It is kept (`Completion.reported_cost_usd`, `client.stats.reported_cost_usd`), but `Usage.cost_usd` always comes from the table, so both backends give comparable cost per question. Latency is wall-clock time of the call, retries included.
