# HTTP API

Niyam serves questions, citations and rule history over HTTP with FastAPI.

## Run it

```bash
make api                                     # uvicorn on port 8080, with reload
uv run uvicorn niyam.api.app:app --port 8080 # the same, without reload
```

Interactive docs are at `http://localhost:8080/docs` once it runs.

Every route also answers under `/api` (`/api/ask`, `/api/health`, ...). The web app
uses that prefix, so its own pages (`/`, `/q`, `/rule/{pid}`) never collide with API
routes. When `web/dist` exists, or `NIYAM_WEB_DIR` names a build, any other GET returns
the web app.

The API starts even when parts of the system are missing. The corpus, the
retrievers, the graph backend, the answer model, the translator and the rule history
store are each built the first time a request needs them. A route whose part cannot
be built answers `503` with the reason, and `GET /health` reports every part.

| Part | Needs | Without it |
|---|---|---|
| Corpus | `NIYAM_DATA_DIR` holding `adgm/passage_corpus.jsonl` (`make data`) | every route that reads passages is `503` |
| Graph | `niyam.graph.hydra.open_backend` and a running HydraDB (`make hydradb`) | `/references` and `/impact` are `503`; `/ask` falls back to `bm25` |
| LLM | `niyam.answer.build_answerer` and `ANTHROPIC_API_KEY` | `/ask` is `503` |
| Translator | `SARVAM_API_KEY` | English works; other languages are `503` naming the variable |
| Rule history | HydraDB at `NIYAM_HYDRADB_URI` (namespace `niyam-rules`) | history routes are `503` |

## Errors

| Status | When |
|---|---|
| `404` | unknown `pid`, or no text of a rule was in force on the date asked |
| `422` | a body or query value fails validation (bad date, `k` out of range, unknown retriever, unsupported language, `until` before `since`) |
| `503` | a part the request needs is missing or unreachable. The body names it: `{"detail": "graph unavailable: ...", "dependency": "graph"}` |

## Questions

### `POST /ask`

| Field | Default | Meaning |
|---|---|---|
| `question` | required | the question, in English or an Indian language |
| `language` | `auto` | `auto` detects it with Sarvam. Or a code: `en`, `hi`, `ta`, `bn`, `hi-IN`, ... |
| `retriever` | `graph`, or `NIYAM_DEFAULT_RETRIEVER` (the hosted service uses `graph_adaptive`) | any name in `retrieve/registry.py`: `graph`, `graph_hybrid`, `graph_adaptive`, `graph_hybrid_adaptive`, `graph_hybrid_adaptive_vec`, `bm25`, `vector`, `hybrid` |
| `k` | `10` | passages to retrieve, 1 to 50 |
| `show_paths` | `true` | passed to the answer model: show graph paths as labels on the passages it reads. Paths are always returned in the response. |

A question in another language is translated to English, answered, and the answer
is translated back. Rule numbers, passage tags such as `[P1]` and quoted English
source text are kept unchanged. `answer_english` always holds the English answer,
and `quote` holds the English source text.

If the requested retriever cannot be built or fails (for example HydraDB is down),
the API answers with `bm25` instead and sets `degraded` with the reason. A failed
translation of the answer also sets `degraded` and returns the English answer.

```bash
curl -s localhost:8080/ask -H 'content-type: application/json' \
  -d '{"question": "May the user still pursue redress after the time limit?"}'
```

```json
{
  "answer": "Yes [P1]. Under Rule 19.17.2 the user \"is entitled to redress\".",
  "language": "en",
  "answer_english": "Yes [P1]. Under Rule 19.17.2 the user \"is entitled to redress\".",
  "cited": [
    {
      "pid": "p-src", "document_id": 3, "passage_id": "19.19.1.(1)",
      "quote": "Subject to Rules 19.17.1 and 19.17.2, where an executed Payment Transaction ...",
      "origin": "seed", "path": []
    },
    {
      "pid": "p-tgt", "document_id": 3, "passage_id": "19.17.2",
      "quote": "Where the Payment Service Provider has failed to provide information, ...",
      "origin": "REFERS_TO",
      "path": [{"from_pid": "p-src", "relation": "REFERS_TO", "to_pid": "p-tgt", "evidence": "Rules 19.17.2"}],
      "tag": 2
    }
  ],
  "paths": [{"from_pid": "p-src", "relation": "REFERS_TO", "to_pid": "p-tgt", "evidence": "Rules 19.17.2"}],
  "connections": [[{"from_pid": "p-src", "relation": "REFERS_TO", "to_pid": "p-tgt", "evidence": "Rules 19.17.2"}]],
  "graph_bookmark": null,
  "graph_consistency": null,
  "retriever_used": "graph",
  "walk": [],
  "degraded": false,
  "degraded_reasons": [],
  "usage": {"input_tokens": 100, "output_tokens": 20, "cost_usd": 0.001, "latency_ms": 0.0, "calls": 1},
  "latency_ms": 0.1,
  "request_id": "0be77509837a4e25b7fb09732d1749a5",
  "graph_reads": [],
  "coverage": {"missing_terms": [], "note": ""}
}
```

The examples on this page come from the test fixtures (four passages, fake answer
model), so ids are short.

`paths` keeps the retrieval steps and direct links between cited passages.
`connections` holds directed citation paths of up to three hops between those
passages. Intermediate passages may be absent from the answer. Each step
quotes the citing phrase. These paths are read after the answer is generated.

`graph_bookmark` and `graph_consistency` describe the last successful Bolt
retrieval read. If only the citation lookup used Bolt, they describe that
lookup. They are null without a graph read or after graph retrieval failed.
The normal consistency is `causal`. A retrieval timeout falls back to
`bm25` and records the reason in `degraded_reasons`. If only the later
citation lookup fails, the API keeps the answer and reports the missing links.

`walk` is filled only by the adaptive retrievers (`graph_adaptive`,
`graph_hybrid_adaptive`). It lists every passage the citation walk reached, with
`admitted` (whether it took a place in the top `k`), `reason`, `chance` (the
scorer's estimate that it is relevant), `via` (the search result it was reached
from), `direction` and `citation` (the citing words on the edge).

Each cited passage has a `tag`: the answer cites it as `[P<tag>]`, its rank in the
retrieval.

`request_id` is one id per request (32 hex characters). Every Bolt read made for
the request carries it as `hydradb.correlation_id` in its transaction metadata.

`graph_reads` lists every HydraDB read made for the answer, in the order it ran:

| Field | Meaning |
|---|---|
| `label` | what the read was for, in plain words |
| `kind` | `cypher`, `algo.MSpaths`, `algo.SPpaths` or `algo.SSpaths` |
| `ms` | time to run the read and fetch its rows, in milliseconds |
| `rows` | rows or paths the node returned, before Niyam drops non-citation steps |
| `consistency` | `causal` or `strong` |
| `bookmark` | the read's bookmark |
| `correlation_id` | the same value as `request_id` |

A live `graph_adaptive` question against the local node made these four reads
(bookmark `sgk:1:...:136`, shortened):

```json
[
  {"label": "citation edges from the search results, outgoing", "kind": "cypher", "ms": 16.368, "rows": 35, "consistency": "causal", "bookmark": "sgk:1:...:136", "correlation_id": "0be77509837a4e25b7fb09732d1749a5"},
  {"label": "citation edges into the search results, incoming", "kind": "cypher", "ms": 11.036, "rows": 40, "consistency": "causal", "bookmark": "sgk:1:...:136", "correlation_id": "0be77509837a4e25b7fb09732d1749a5"},
  {"label": "links among cited rules", "kind": "cypher", "ms": 7.986, "rows": 10, "consistency": "causal", "bookmark": "sgk:1:...:136", "correlation_id": "0be77509837a4e25b7fb09732d1749a5"},
  {"label": "multi-hop connections among cited rules (algo.MSpaths)", "kind": "algo.MSpaths", "ms": 16.11, "rows": 4, "consistency": "causal", "bookmark": "sgk:1:...:136", "correlation_id": "0be77509837a4e25b7fb09732d1749a5"}
]
```

The first two come from the citation walk of the graph retrievers. The last two
run after the answer, whenever it cites two or more passages, so `bm25`,
`vector` and `hybrid` answers can list them too. The list is empty when no read
ran or every read failed: a failed read is not listed. The readiness probe made
when a backend is first opened is not listed.

`coverage` names the question's words that occur in no passage of the corpus.
Words come from the BM25 tokenizer, and common words are dropped with the answer
check's stopword list. A word is in the corpus or it is not, so there is no
threshold. A translated question is checked in English. `note` is empty when
nothing is missing, else for example:

```json
{"missing_terms": ["GST", "Mumbai"], "note": "Not found anywhere in the ADGM corpus: GST, Mumbai. The answer cannot rely on the corpus for these."}
```

## Passages and citations

### `GET /search?q=COBS 19.17.2&k=8`

Finds passages for the web app's search. A rule number, with or without its rulebook
(`COBS 19.17.2`, `19.17.2`, `PRU 4.13.11(1)`), matches passage ids first; the rest are
BM25 hits on the words. `match` says which.

```json
[{"pid": "p-tgt", "document_id": 3, "document": "COBS", "passage_id": "19.17.2", "snippet": "Where the Payment Service Provider ...", "match": "number"}]
```

### `GET /passages/{pid}`

```json
{"pid": "p-tgt", "document_id": 3, "passage_id": "19.17.2", "text": "Where the Payment Service Provider ..."}
```

### `GET /passages/{pid}/references`

What the passage cites.

```json
{
  "pid": "p-src",
  "references": [
    {"pid": "p-tgt", "document_id": 3, "passage_id": "19.17.2", "text": "Where the ...", "relation": "REFERS_TO", "evidence": "Rules 19.17.2"},
    {"pid": "p-time", "document_id": 3, "passage_id": "19.17.1", "text": "A Payment Service User must notify ...", "relation": "REFERS_TO", "evidence": "Rules 19.17.1"}
  ]
}
```

### `GET /passages/{pid}/impact?hops=1`

What cites the passage: the rules to review when it changes. `hops=1` lists direct
citers, `hops=2` adds the passages that cite those. Each comes with its path to
the passage asked about.

```json
[
  {
    "pid": "p-src", "document_id": 3, "passage_id": "19.19.1.(1)", "text": "Subject to Rules ...", "hops": 1,
    "path": [{"from_pid": "p-src", "relation": "REFERS_TO", "to_pid": "p-time", "evidence": "Rules 19.17.1"}]
  },
  {
    "pid": "p-tgt", "document_id": 3, "passage_id": "19.17.2", "text": "Where the ...", "hops": 1,
    "path": [{"from_pid": "p-tgt", "relation": "REFERS_TO", "to_pid": "p-time", "evidence": "Rule 19.17.1"}]
  }
]
```

### `GET /paths?from=PID&to=PID&max_hops=4&limit=3`

Follow citations in their written direction. Both passage IDs must exist.
The hop bound is 1 to 4 and the path limit is 1 to 10. The response contains
`paths` (a list of lists of steps, as in `connections`) and a nullable `message`.
An empty search returns 200 with a bounded result.

```json
{"paths": [], "message": "no path within 2 hops"}
```

### `GET /passages/{pid}/dependents?hops=3`

The response has the same shape as `/impact`. This route accepts 1 to 3 hops
and uses one incoming path query. Each rule appears once with its shortest
accepted path to the requested rule. The existing `/impact` limit stays at 2.
See [HydraDB limits](HYDRADB.md#limits-we-hit) for how paths are filtered.

### `GET /rules/most-cited?limit=20`

Return the top 1 to 100 passages by incoming current citations. Ties use the
passage ID. The bookmark identifies the cached snapshot.

```json
{"graph_bookmark": "sgk:...", "rules": [{"pid": "p-time", "citations": 2}]}
```

### `GET /documents/citations`

Count directed citations between document pairs, including citations within
one document. Both count routes cache their first result. Run
`uv run niyam graph most-cited --refresh` after a graph update.

```json
{"graph_bookmark": "sgk:...", "documents": [{"from_document_id": 3, "to_document_id": 3, "citations": 3}]}
```

## Rule history

A rule's text is versioned in SelfGraph (`niyam.temporal.RuleHistory`). An
amendment writes a new version with an effective date and a source. SelfGraph
retires the older version (`contradiction="supersede"` on a relation with
`max_count: 1`), keeps it, and links it to the version that replaced it. A rule that
was never amended reads as version 1 from the corpus with `"recorded": false`.

### `POST /amendments`

```bash
curl -s localhost:8080/amendments -H 'content-type: application/json' -d '{
  "pid": "p-time",
  "text": "A Payment Service User must notify the provider within 18 months.",
  "effective_date": "2025-04-01",
  "source": "Circular 7/2025"
}'
```

`201`:

```json
{
  "pid": "p-time", "document_id": 3, "passage_id": "19.17.1",
  "version": 2, "previous_version": 1,
  "effective_date": "2025-04-01", "source": "Circular 7/2025",
  "recorded_at": "2026-12-14T16:23:25.892473Z",
  "superseded": true, "warnings": ["relation_superseded"]
}
```

`warnings` are SelfGraph's write warnings. A backdated amendment that lands before
a later version gives `contradiction_out_of_order`; it still answers for its own
period.

### `GET /passages/{pid}/history`

Every version, oldest effective date first. `status` is `in_force`, `superseded`
or `scheduled` (effective date still to come).

```json
{
  "pid": "p-time",
  "versions": [
    {
      "version": 1, "text": "A Payment Service User must notify the provider within 13 months.",
      "source": "original text",
      "effective_from": "1970-01-01T00:00:00Z", "effective_until": "2025-04-01T00:00:00Z",
      "superseded_by": 2, "previous_version": null, "status": "superseded",
      "recorded": true, "recorded_at": "2026-12-14T16:23:25.771271Z",
      "pid": "p-time", "document_id": 3, "passage_id": "19.17.1"
    },
    {
      "version": 2, "text": "A Payment Service User must notify the provider within 18 months.",
      "source": "Circular 7/2025",
      "effective_from": "2025-04-01T00:00:00Z", "effective_until": null,
      "superseded_by": null, "previous_version": 1, "status": "in_force",
      "recorded": true, "recorded_at": "2026-12-14T16:23:25.892473Z",
      "pid": "p-time", "document_id": 3, "passage_id": "19.17.1"
    }
  ]
}
```

The first text of an amended rule is given the effective date 1970-01-01, because
the corpus does not say when it took effect.

### `GET /passages/{pid}/as-of?date=2025-03-31`

The version in force on that date, read with SelfGraph `as_of`. Same shape as one
history entry. `404` when no text was in force then.

### `GET /changes?since=2025-01-01&until=2025-06-30&by=effective`

| `by` | Window | How |
|---|---|---|
| `effective` (default) | effective date in `[since, until]` | the stored versions, filtered by their effective date |
| `recorded` | stored in `(since, until]` | SelfGraph `graph.diff(since, until)` |

`since` and `until` are ISO dates or times; `until` defaults to now. With
`by=recorded`, `retired` lists the versions retired in the window as `[pid, version]`.

```json
{
  "since": "2025-01-01T00:00:00Z", "until": "2025-06-30T00:00:00Z", "by": "effective",
  "changes": [
    {
      "pid": "p-time", "document_id": 3, "passage_id": "19.17.1", "kind": "amended",
      "version": 2, "previous_version": 1,
      "effective_date": "2025-04-01T00:00:00Z", "recorded_at": "2026-12-14T16:23:25.892473Z",
      "source": "Circular 7/2025",
      "old_text": "A Payment Service User must notify the provider within 13 months.",
      "new_text": "A Payment Service User must notify the provider within 18 months."
    }
  ],
  "retired": []
}
```

The same story runs offline, with no server and no key:

```bash
uv run python -m niyam.temporal.demo
```

## Health

### `GET /health`

The optional `hydradb` object reports `ready` from the admin readiness probe,
cumulative `query_failures` and `query_timeouts`, total resident `cache_bytes`
and `mean_query_ms` (row query time summed across scopes divided by query
count). Missing probes or metrics leave fields null. The main graph check
uses Bolt and still works with the admin port closed.

Always `200`. `status` is `ok` when every check passes, otherwise `degraded`.
Output with the corpus present and nothing else running:

```json
{
  "status": "degraded",
  "corpus": {"ok": true, "detail": "13015 passages"},
  "graph": {"ok": false, "detail": "graph unavailable: module niyam.graph.hydra is not installed"},
  "llm": {"ok": false, "detail": "LLM unavailable: AttributeError: module 'niyam.answer' has no attribute 'build_answerer'"},
  "translator": {"ok": false, "detail": "SARVAM_API_KEY not set; English only"},
  "passages": 13015
}
```

## Indian languages (Sarvam)

`niyam.i18n.Translator` calls Sarvam's REST API with the key in the
`api-subscription-key` header:

- `POST https://api.sarvam.ai/text-lid` detects the language (input up to 1000 characters).
- `POST https://api.sarvam.ai/translate` translates with model `sarvam-translate:v1`,
  `mode: formal` and `numerals_format: international`. Input is limited to 2000
  characters per call for this model (1000 for `mayura:v1`), so longer text is split
  at sentence ends.

It supports the 22 languages of `sarvam-translate:v1` (`bn`, `gu`, `hi`, `kn`, `ml`,
`mr`, `od`, `pa`, `ta`, `te`, `as`, `brx`, `doi`, `kok`, `ks`, `mai`, `mni`, `ne`,
`sa`, `sat`, `sd`, `ur`) plus English. It retries twice on `429` and `5xx` and on
timeouts, with a 20 second timeout per call.

No Sarvam key was available while this was built. The translator was checked only
against mocks of the documented API (`tests/i18n`, `tests/api`), not against the live
service.

## Testing and overrides

Heavy objects live in `niyam.api.deps.Services`. Tests pass fakes and install them
through the FastAPI dependency:

```python
from niyam.api.app import app
from niyam.api.deps import Services, get_services

services = Services(passages=..., retrievers={"graph": ...}, backend=..., answerer=...,
                    translator=..., history=...)
app.dependency_overrides[get_services] = lambda: services
```

`uv run pytest tests/api tests/i18n tests/temporal` runs every route, the fallback to
`bm25`, the translation round trip and rule history without a database, network or key.

### Answer check in `/ask`

Every `/ask` response carries `citation_check`: the result of checking the English answer against the passages it cites. `ok` is false when a citation tag points at no passage, when a sentence is not supported by the passage it cites, or when the answer contains a figure, time period or rule number that no cited passage holds (`unsupported_figures`). The answer is still returned; the caller decides what to do with a failed check. See [TRUST.md](TRUST.md).

## Access control and limits

| Setting | Effect |
|---|---|
| `NIYAM_API_KEY` | When set, every route that changes stored data (amendments, citation reviews, obligation extraction) needs this key in `Authorization: Bearer <key>` or `X-API-Key`. Reads, `/ask` and `/answers/check` stay open. When unset, write routes are open: local development only. |
| `NIYAM_ASK_PER_MINUTE` | Questions a minute for one client on `/ask`. Default 20. `0` turns the limit off. |
| `NIYAM_ASK_DAILY_LIMIT` | Questions a day across all clients. Default `0`, no cap. The Render blueprint sets 300. |

`GET /health` reports these under `access`. A refused write returns 401, a limited question 429.

This is a shared key, not user accounts. Reviewer names on citation reviews are still whatever the caller sends.

## Change impact report

`GET /passages/{pid}/impact-report?hops=3&since=2025-01-01&format=json`

What to re-check after a rule changes. Read-only.

| Parameter | Meaning |
|---|---|
| `hops` | 1 to 3, default 3. How far to follow citations backwards. |
| `since` | Optional ISO date. Only amendments whose effective date is on or after it are listed. Without it, every recorded amendment. |
| `format` | `json` (default) or `markdown`. |

The JSON has:

| Field | What |
|---|---|
| `pid`, `rule` | The rule: `document`, `passage_id` and `quote` (its text, up to 1,200 characters). |
| `generated_at`, `graph_bookmark` | When the report was made, and the HydraDB bookmark of the dependents read. |
| `hops`, `since` | The parameters used. |
| `dependents` | Every passage that cites the rule within `hops`, nearest first: `pid`, `document`, `passage_id`, `hops`, `citing_words` (its own citing phrase) and `path`. `path` is the edges from the dependent to the rule; each edge carries `review`, the latest review (`status` approved or rejected, `reviewer`, `at`), or null when no one has reviewed it. |
| `obligations` | Obligations stored for the rule and its dependents, with every stored field (`pid`, `actor`, `modality`, `action`, `condition`, `deadline`, `quote`, ...). Nothing is extracted on request. |
| `changes` | Amendments to the rule and its dependents: `date` (effective), `kind`, `summary`, `pid`, `passage_id`, `version`, `source`. |
| `counts` | Number of dependents, obligations and changes. |
| `markdown` | The memo below, as text. |

`format=markdown` returns the memo as `text/markdown` with
`Content-Disposition: attachment; filename="impact-<passage_id>.md"`. It has a
title, the rule text, a table of dependents with hops, citing words, path and
review of each edge, the obligations to re-check, the changes, the graph bookmark
and the notice "Generated from the ADGM corpus by Niyam. Not reviewed by a
qualified person."

Unknown pid: 404. Bad `hops`, `since` or `format`: 422. A store that is down: 503
with `dependency` set to `graph`, `trust graph` or `rule history`.

From the local HydraDB node (document 4, rule 1.2.2, trimmed to two of six
dependents):

```json
{
  "pid": "b8f50488-8fd2-4f32-a6c6-d841b3c60c37",
  "rule": {
    "document": 4,
    "passage_id": "1.2.2",
    "quote": "In regard to fees payable on an annual basis pursuant to these Rules:\n(a)\tthe initial annual fee must be paid in full to the Regulator within twenty days ..."
  },
  "generated_at": "2026-12-14T21:08:51.538713Z",
  "graph_bookmark": "sgk:1:64656661756c74:64656661756c74:63656c6c2d30:136",
  "hops": 3,
  "since": null,
  "dependents": [
    {
      "pid": "47c0063b-14dc-43a0-8e44-7b5238750a0c",
      "document": 4,
      "passage_id": "7.1.2",
      "hops": 1,
      "citing_words": "Rule 1.2.2(a)",
      "path": [
        {"from_pid": "47c0063b-14dc-43a0-8e44-7b5238750a0c", "relation": "REFERS_TO",
         "to_pid": "b8f50488-8fd2-4f32-a6c6-d841b3c60c37", "evidence": "Rule 1.2.2(a)",
         "review": null}
      ]
    },
    {
      "pid": "a2ed572d-bcf6-4660-b11b-d8db3a7aad92",
      "document": 4,
      "passage_id": "7.1.2.Guidance",
      "hops": 2,
      "citing_words": "Rule 7.1.1 and 7.1.2",
      "path": [
        {"from_pid": "a2ed572d-bcf6-4660-b11b-d8db3a7aad92", "relation": "REFERS_TO",
         "to_pid": "47c0063b-14dc-43a0-8e44-7b5238750a0c", "evidence": "Rule 7.1.1 and 7.1.2",
         "review": null},
        {"from_pid": "47c0063b-14dc-43a0-8e44-7b5238750a0c", "relation": "REFERS_TO",
         "to_pid": "b8f50488-8fd2-4f32-a6c6-d841b3c60c37", "evidence": "Rule 1.2.2(a)",
         "review": null}
      ]
    }
  ],
  "obligations": [],
  "changes": [],
  "counts": {"dependents": 6, "obligations": 0, "changes": 0},
  "markdown": "# Change impact report: Document 4, passage 1.2.2\n..."
}
```

A row of the memo's dependents table for the second one:

```text
| Document 4, passage 7.1.2.Guidance | 2 | Rule 7.1.1 and 7.1.2 | 7.1.2.Guidance -> 7.1.2 -> 1.2.2 | not reviewed; not reviewed |
```

The live node holds no stored obligations, reviews or amendments yet, so those
lists are empty there. `tests/trust/test_impact.py` covers them on embedded Kuzu.

## Applicability register and watchlist

Routes in `src/niyam/api/routes_applicability.py`. The POST and DELETE routes write
to the regulation graph, so they need the API key when `NIYAM_API_KEY` is set
(`X-API-Key` or `Authorization: Bearer`). See [TRUST.md](TRUST.md#applicability-register)
for how assessments and watches are stored.

An `Assessment`:

| Field | Meaning |
|---|---|
| `id` | the decision trace id |
| `pid`, `document`, `document_id`, `passage_id` | the rule; `document` is the rulebook short name, such as `COBS` |
| `verdict` | `applies`, `does_not_apply` or `partly` |
| `reviewer`, `rationale`, `made_at` | who, why, when |
| `obligation_id` | the obligation it is about, or null for the whole rule |
| `status` | `active` (current), `completed` (superseded), `reversed` (withdrawn) |
| `superseded_by`, `supersedes` | ids of the next and previous assessment of the rule |
| `stale`, `stale_reason` | true when the rule was amended, or a step relation retired, after it was made |
| `withdrawn_by`, `withdrawn_reason`, `withdrawn_at` | set when it was withdrawn |

### `POST /passages/{pid}/applicability`

Body `{"verdict", "reviewer", "rationale", "obligation_id"?}`. Returns the new
`Assessment`. The rule's active assessment, if any, becomes `completed`.

```json
{"verdict": "partly", "reviewer": "Ben Lee", "rationale": "Only the retail book is in scope."}
```

```json
{
  "id": "decision:applicability-9f9c54f26e6d4cadb8b8832337dc78ed",
  "pid": "p-time", "verdict": "partly", "reviewer": "Ben Lee",
  "rationale": "Only the retail book is in scope.", "obligation_id": null,
  "status": "active", "stale": false, "stale_reason": null,
  "made_at": "2026-12-14T21:35:25.232680Z",
  "superseded_by": null,
  "supersedes": "decision:applicability-33a67b053edc4977954197c16e102c7d",
  "withdrawn_by": null, "withdrawn_reason": null, "withdrawn_at": null,
  "document": "COBS", "document_id": 3, "passage_id": "19.17.1"
}
```

422 for an unknown verdict, an empty reviewer or rationale, or an obligation that is
not stored for this passage. 404 for an unknown passage.

### `GET /passages/{pid}/applicability`

`{"current": Assessment | null, "history": [Assessment, ...], "amendments_checked": true}`.
History is oldest first. In the example above the first assessment comes back with
`"status": "completed"` and `"superseded_by": "decision:applicability-9f9c..."`.
`amendments_checked` is false when the rule history could not be read.

### `POST /passages/{pid}/applicability/withdraw`

Body `{"reviewer", "reason"}`. Returns the withdrawn `Assessment` with
`"status": "reversed"` and `withdrawn_by`, `withdrawn_reason`, `withdrawn_at` set.
404 when the rule has no active assessment.

### `GET /applicability?verdict=&reviewer=&document=`

The active assessment of every assessed rule. `reviewer` matches part of the name;
`document` takes a rulebook name (`COBS`, `PRU`, `FSMR`, any case) or a document id.
Counts are over the listed items.

```json
{
  "counts": {"applies": 0, "does_not_apply": 0, "partly": 1, "stale": 1},
  "items": [
    {"id": "decision:applicability-9f9c...", "pid": "p-time", "verdict": "partly",
     "status": "active", "stale": true,
     "stale_reason": "rule amended after this assessment: version 2 (Circular 7/2025), recorded 2026-12-14T21:35:25+00:00",
     "document": "COBS", "document_id": 3, "passage_id": "19.17.1", "...": "..."}
  ],
  "amendments_checked": true
}
```

### `GET /applicability/export?format=csv|markdown`

The register as a file (`Content-Disposition: attachment`), with the same filters.

```text
document,passage_id,pid,verdict,reviewer,made_at,stale,rationale,obligation_id,id
COBS,19.17.1,p-time,partly,Ben Lee,2026-12-14T21:35:25+00:00,yes,Only the retail book is in scope.,,decision:applicability-9f9c...
```

### `POST /watchlist/{pid}` and `DELETE /watchlist/{pid}?reviewer=`

POST body `{"reviewer"}`. Both return
`{"pid", "reviewer", "watching", "watched_at", "removed_at", "preference_id"}`.
DELETE answers 404 when the reviewer does not watch the rule.

### `GET /watchlist?reviewer=&since=&by=recorded&hops=2`

Watched rules (all reviewers when `reviewer` is empty), with the amendments to each
rule and to the rules that cite it within `hops` (1 or 2). Changes are listed from
`since`, or from `watched_at`. `by=recorded` uses the time an amendment was stored,
`by=effective` its effective date. Only dependents with a change are listed;
`dependents` is the count of all of them.

```json
{
  "by": "recorded", "hops": 2, "dependents_checked": true, "changes_checked": true,
  "items": [
    {
      "pid": "p-time", "document": "COBS", "document_id": 3, "passage_id": "19.17.1",
      "reviewer": "Asha Rao", "watched_at": "2026-12-14T21:35:25.517856Z",
      "since": "2026-12-14T21:35:25.517856Z", "changes": [], "dependents": 1,
      "changed_dependents": [
        {"pid": "p-src", "document": "COBS", "document_id": 3, "passage_id": "19.19.1.(1)",
         "hops": 1,
         "changes": [{"kind": "amended", "version": 2, "previous_version": 1,
                      "effective_date": "2025-05-01T00:00:00Z",
                      "source": "Circular 8/2025", "new_text": "Refund within one day.",
                      "...": "..."}]}
      ]
    }
  ]
}
```

## Citation extraction playground

`POST /extract` previews the links a pasted rule would create. It uses the graph
builder's citation resolver and definition pattern against the passage corpus.
It makes no model call, opens no database and saves nothing. It works without a
write key, including when `NIYAM_API_KEY` is set.

Send `text` (1 to 6,000 characters). For local references, give the source
rulebook as `document` (for example `"COBS"`, any case) or `document_id` (for
example `3`). Without either, named references such as `section 58 of FSMR`
and the resolver's usual FSMR fallback still work. A relative clause such as
`paragraph (2)` lacks an enclosing rule number in the playground.

```bash
curl -s localhost:8080/extract -H 'content-type: application/json' \
  -d '{"document":"COBS","text":"Subject to Rule 19.17.1 and section 58 of FSMR."}'
```

In the ADGM corpus this gives two resolved mentions. The first points to COBS
19.17.1. The second points to the heading and both clauses of FSMR section 58.

- `mentions` gives each `citation` with `start`, `end`, `resolved` and `targets`.
  An unresolved mention has an empty target list and a `reason`.
- Each target gives the passage's `pid`, `label` (book and passage number),
  `quote` (first 300 characters), `confidence` and `resolver`.
- `defined_terms` gives each exact `term` with `start` and `end`. `defined_here`
  marks the occurrence that defines the term. `defining_pids` lists the corpus
  passages that define it. A term defined only in the pasted text has an empty list.
- `counts` gives totals for `mentions`, `resolved` and `unresolved`. Each number
  in a list or range counts separately. They share the original phrase and offsets.
- `note` says this is a dry run.

Offsets count Unicode characters from zero. The end is exclusive, so Python's
`text[start:end]` gives the exact citation or term, including any internal spaces.

Invalid text length, unknown books, conflicting document fields and range numbers
too large for the resolver return `422`.
The per-client limit uses `NIYAM_ASK_PER_MINUTE` (default 20, zero disables it).
Exceeding it returns `429`. Extractions have their own counter and use none of
the daily question allowance.

## Dated answers with `POST /ask`

Set `as_of` to an ISO date to use the rule text in force at midnight UTC on
that date. Add `known_at` to limit the answer to what the history store knew
at that instant. It accepts an ISO timestamp and treats a missing time zone
as UTC. Omit `known_at` to include all recorded amendments, including later
corrections. Without `as_of`, both options have no effect, the service skips
history reads and `as_of_check` is null.

Retrieval and the optional exception check still use the current corpus and
citation graph. The service then looks up the selected passages in the same
history as the `as-of` and `replay` routes. The answer, citation tags, quotes
and answer check use the resulting evidence in its original order. A path
that quotes words missing from the dated source is omitted. The service
does not rebuild the graph or search again for older rules.

```json
{
  "question": "When must the Payment Service Provider refund an unauthorised transaction?",
  "language": "en",
  "retriever": "bm25",
  "as_of": "2026-04-01"
}
```

With the **simulated** demo amendment of COBS 19.19.1.(2), the response includes
this `as_of_check`. The example used the ADGM corpus, embedded history and a
recording answerer.

```json
{
  "as_of": "2026-04-01",
  "known_at": null,
  "versions_used": [
    {
      "pid": "e11a33b1-6c12-4fab-944f-8408e2a7eb74",
      "label": "COBS 19.19.1.(2)",
      "version": 2,
      "effective_from": "2026-04-01T00:00:00Z",
      "effective_to": null,
      "source": "Simulated circular for the demo (not a real ADGM amendment)"
    }
  ],
  "unchanged": 9,
  "dropped": [],
  "note": "Retrieval used the current corpus and citation graph."
}
```

For `2026-03-01`, the quote for `[P3]` reads “the end of the day following the
day on which it becomes aware”. On `2026-04-01` the simulated version reads
“the end of the Business Day on which it becomes aware”. Adding a `known_at`
from before the amendment was recorded brings back the original wording.

- `versions_used` lists every recorded version supplied for the answer.
  `effective_to` is exclusive and null when no end was known.
- `unchanged` counts passages kept from the corpus because no history was
  recorded by the requested time.
- `dropped` lists passages with recorded history but no text in force on the
  requested date. Their places are left unfilled and the remaining tags start
  at `[P1]`.
- If any history read fails, all passages keep their current corpus text.
  `unchanged` counts them all, `degraded` is true and both `degraded_reasons`
  and `as_of_check.note` explain the fallback.
