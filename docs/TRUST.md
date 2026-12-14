# Trust features

A compliance user has to show where an answer came from and who checked it. These
features use SelfGraph's own trust and knowledge model for that. None of them
changes how the registered retrievers rank or select passages, or the answer and
judge prompts, so the published benchmark does not move.

| Feature | SelfGraph API | Where |
|---|---|---|
| Evidence behind every citation edge | `insert.facts` with `evidence`, `relations.evidence` | `graph/build.py`, `graph/schema.py` |
| Build quality report | `readiness()` | `trust/readiness.py`, `niyam trust readiness` |
| Reviewed citations | `relations.certify`, `relations.uncertify`, `decisions.create` | `trust/review.py` |
| Answer checks | `check_citations` plus a strict figure check | `trust/citation_check.py` |
| Obligation register | `insert.facts` (entities, relations, evidence) | `trust/obligations.py` |
| Dated answers and audit replay | `neighbors(as_of=, known_at=)`, `diff(...).timeline()` | `temporal/history.py` |
| Agent access | `selfgraph mcp --read-only` | `make mcp` |

The HTTP routes are in `src/niyam/api/routes_trust.py`. The CLI group is
`niyam trust`. Both use the HydraDB node from the settings. Set
`NIYAM_TRUST_STORE=/path/graph.kuzu`, or pass `niyam trust --local PATH`, to use an
embedded Kuzu graph instead. Review and obligation commands write to the graph
they use.

## Evidence behind every citation edge

The build now passes one SelfGraph evidence record with each `REFERS_TO`
relation:

| Field | Value |
|---|---|
| `source_id` | the pid of the citing passage |
| `quote` | the citing phrase, the same text as the `citation` property |
| `start_offset`, `end_offset` | where the phrase first appears in the citing passage |
| `confidence` | the resolver confidence, the same value as the `confidence` property |

SelfGraph gives evidence written without a source the version
`<source_id>:manual`, so its id can be computed in advance. The edge set and
every edge property stay the same. Writing a stored relation again with the same
properties keeps its revision and its `created_at` and only adds the evidence
records (checked on embedded Kuzu).

The build's pending check reads the evidence nodes by id through the store's
`match_nodes` primitive. A graph built before this change has every edge but no
evidence, so the build finds the missing records and writes those relations
again with evidence. A second run finds nothing to write. The check also skips the
types the trust layer adds (`Obligation`, `Actor`, `Reviewer`, `FROM_PASSAGE`,
`BINDS`), so stored obligations and reviews do not fail the build.

`PART_OF`, `DEFINES` and `USES_TERM` have no evidence. They come from the
passage structure and the definition pattern, not from a quoted phrase.

## Build quality report

After a build, `graph.readiness()` runs over the namespace. Its counts and lint
are saved in `results/graph_stats.json` under the key `readiness`.

```bash
uv run niyam trust readiness              # print the saved report
uv run niyam trust readiness --json
uv run niyam trust readiness --refresh    # run it now; it reads the whole namespace
```

`GET /trust/readiness` returns the saved report. It is not run on request.

Lint codes that matter here: `unsupported_fact` counts current relations with no
evidence. After the evidence upgrade it should equal the number of `PART_OF`,
`DEFINES` and `USES_TERM` relations (14,257 for the full corpus), not 28,391.
`orphan_entity` lists entities with no current relation.

Run on the full corpus loaded into embedded Kuzu (13,117 entities, 28,391
relations), first without evidence as the live graph is now, then upgraded:

```text
load without evidence                          35.0 s
upgrade: 14134 stored relations have no evidence yet
  rewrite with evidence, then readiness          35.9 s
readiness alone                                 6.7 s
repeat: Stored facts match. No writes needed.   9.4 s
counts: Document 40, Passage 13015, Term 62
        DEFINES 63, PART_OF 13015, REFERS_TO 14134, USES_TERM 1179
lint:   unsupported_fact 14257  (= PART_OF + USES_TERM + DEFINES)
```

## Reviewed citations

An analyst approves or rejects one citation edge.

- Approve: `relations.certify(id, by=reviewer)`. The mark is stored on the edge
  with `certified_at` and `certified_by`. SelfGraph keeps a certified edge when a
  later write would retire it, and `retrieve` puts it first among equally close
  facts.
- Reject: `relations.uncertify(id)` if the edge was certified. The edge stays, so
  retrieval does not change.
- Both: `decisions.create(title, steps=[relation_id], actor_entity="reviewer:...",
  summary="approve" or "reject", rationale=note)`. That is the trail of who decided
  what and why. Every certification mark is also kept in the edge's
  `certifications`, with `until` set when it was removed.

The review queue lists current `REFERS_TO` edges with resolver confidence below
1.0 that are not certified and have no review yet, lowest confidence first. On the
full corpus that is 8,769 of 14,134 edges (0.85: 6,501, 0.7: 1,216, 0.9: 616,
0.8: 341, 0.5: 95). The API keeps the list for five minutes.

```bash
uv run niyam trust queue --limit 10
uv run niyam trust citation FROM_PID TO_PID
uv run niyam trust review FROM_PID TO_PID --approve --by "Asha Rao" --note "Checked"
```

`GET /citations/p-src/p-tgt` (test fixture):

```json
{
  "from_pid": "p-src",
  "to_pid": "p-tgt",
  "relation_id": "relation:71d77ee76d40ae535b646e9b",
  "citation": "Rules 19.17.1 and 19.17.2",
  "context": "Subject to Rules 19.17.1 and 19.17.2, where an executed Payment Transaction was n",
  "resolver": "rule",
  "confidence": 1.0,
  "evidence": [
    {
      "source_id": "p-src",
      "source_version": "p-src:manual",
      "quote": "Rules 19.17.1 and 19.17.2",
      "start_offset": 11,
      "end_offset": 36,
      "confidence": 1.0
    }
  ],
  "status": "unreviewed",
  "certified_by": null,
  "certified_at": null,
  "certifications": [],
  "reviews": []
}
```

`POST /citations/p-src/p-tgt/review` with
`{"reviewer": "Asha Rao", "decision": "approve", "note": "Both rules checked against the rulebook"}`
returns the same record with:

```json
{
  "status": "approved",
  "certified_by": "Asha Rao",
  "certified_at": "2026-12-14T18:09:52.725892Z",
  "certifications": [{"by": "Asha Rao", "at": "2026-12-14T18:09:52.725892Z", "until": null}],
  "reviews": [
    {
      "decision_id": "decision:review-71d77ee76d40ae535b646e9b-68a9cdfd8ece",
      "reviewer": "Asha Rao",
      "decision": "approve",
      "note": "Both rules checked against the rulebook",
      "at": "2026-12-14T18:09:52.740069Z"
    }
  ]
}
```

`GET /citations/review-queue?limit=5`:

```json
{
  "pending": 1,
  "items": [
    {
      "from_pid": "p-src",
      "to_pid": "p-time",
      "relation_id": "relation:c2a73af86e6b39508bb3ed34",
      "citation": "Rules 19.17.1 and 19.17.2",
      "context": "Subject to Rules 19.17.1 and 19.17.2, where an executed Payment Transaction was n",
      "resolver": "rule",
      "confidence": 0.7
    }
  ]
}
```

Unknown edge: 404. Bad decision word: 422. Graph down: 503 with
`"dependency": "trust graph"`.

## Answer checks

`niyam.trust.citation_check.check_answer(answer, retrieval)` is a pure function
with no model call. `retrieval` is the `Retrieval` the answer was written from
(its passages are P1, P2, ... in order), a list of passages, or a mapping from the
number to the passage.

1. The [P1], [P1][P3] and [P1, P3] tags become [1] and [1, 3], and each passage
   becomes a numbered record with its document and passage number as a header.
   SelfGraph's `check_citations` then reports tags that point at no passage,
   sentences with no tag, and cited sentences with a name or number that none of
   their cited passages hold.
2. SelfGraph checks every capitalized word, so words that only open a sentence
   ("Under", "Where") and reference labels ("Rule", "Section") are taken out of
   its list of missing terms. `selfgraph_ok` keeps its raw verdict.
3. A strict figure check. SelfGraph 0.3.0 splits words at the decimal point, so it
   accepts "1.25%" against a passage that says "25.1%". This check keeps whole
   numbers, percentages ("25.1%", "25.1 per cent"), time periods ("13 months",
   "thirty (30) days", "13-month") and rule numbers ("Rule 19.17.1(a)",
   "Section 3.2"), and reports each one that no cited passage holds as
   `unsupported_figures`. A rule number also matches the passage number of a
   cited passage.

`ok` is true when there are no unsupported sentences, unknown citations or
unsupported figures. Sentences with no tag are listed but do not make `ok` false.

`POST /answers/check`:

```json
{
  "answer": "The user must notify the provider within 13 months [P1]. The fee is 1.25% [P1]. See [P2].",
  "cited": [{"pid": "p-time"}]
}
```

`cited[i].n` is the number the answer uses for that passage. It defaults to the
place in the list. Response:

```json
{
  "ok": false,
  "selfgraph_ok": false,
  "unsupported_sentences": [
    {"sentence": "The fee is 1.25% [P1].", "cited": ["P1"], "missing": ["25"]},
    {"sentence": "See [P2].", "cited": ["P2"], "missing": ["See"]}
  ],
  "unknown_citations": ["P2"],
  "uncited_sentences": [],
  "unsupported_figures": [
    {"figure": "1.25%", "kind": "percentage", "sentence": "The fee is 1.25% [P1]."}
  ]
}
```

To wire it into `/ask`: after `answer = answerer.answer(question, retrieval)`,
call `check_answer(answer.text, retrieval)` and return the result as a new
optional field. Run it on the English answer, before translation.

## Obligation register

`POST /passages/{pid}/obligations` extracts the obligations of one passage with
the project's LLM client (`niyam.answer.llm.LLMClient`, the API or the Claude CLI,
every call cached on disk) and a strict JSON prompt. Each record has the actor
(who must), the modality (`must`, `must not`, `may`, `should`), the action, the
condition, the deadline or time limit, and the exact quote. A record is kept only
if its quote is in the passage text and its modality is one of the four words.
Others are returned under `rejected` with the reason. A passive duty that names
no one is kept with the actor `Unspecified`.

The records are written with `insert.facts`:

```text
(Obligation {pid, document_id, passage_id, actor, actor_entity, modality,
             action, quote, condition?, deadline?, model?})
    -[FROM_PASSAGE]-> (Passage)
    -[BINDS]-> (Term)    when the actor is a defined term in the graph
    -[BINDS]-> (Actor)   otherwise
```

Both relations carry an evidence record with the passage as source and the quote
with its offsets. Obligation ids are derived from the record, so the call is
idempotent: when obligations are stored for the passage it returns them with
`"stored": true` and makes no model call. `?refresh=true` extracts again and
removes stored obligations the new run no longer finds.

`GET /passages/{pid}/obligations` returns what is stored and never calls the
model. `GET /obligations?actor=&modality=&document_id=&limit=` lists the register
(actor matches part of the name in any case). CLI:
`niyam trust obligations PID [--refresh]`.

This is meant for one passage or one section at a time. Do not run it over all
13,015 passages.

Live check with the Claude CLI backend (`claude-haiku-5-5`), three real passages
that contain "must", stored in embedded Kuzu:

| Passage | Actor | Modality | Action | Condition | Deadline |
|---|---|---|---|---|---|
| 6 PART 5.13.2.1.(3) | Fund Manager | must | pay the full proceeds of the redemption to the Unitholder | on agreeing to a redemption of Units within (2), unless it has reasonable grounds for withholding payment | within any reasonable period specified in the Constitution or the Prospectus |
| 11 4.6.3.(3) | Unspecified | must | ensure the content and format of the Prospectus made available to the public are identical to the version approved by the Regulator | where the Prospectus is made available to the public in accordance with (2) | at all times |
| 17 Part 12.Chapter 1.135.(1) | Regulator | must | give written notice of its intention to the Recognised Body or Remote Body concerned | before giving a Direction under sections 132 or 133 or making a Revocation Order under section 134(2) or (3) | none |

All three quotes were found in the passage text, and each obligation was stored
with its `FROM_PASSAGE` and `BINDS` relations and their evidence offsets.

## Dated answers and audit replay

SelfGraph tracks two times: when a fact is in effect (`as_of`) and when the graph
learned it (`known_at`). `RuleHistory.replay(pid, effective, known_at)` reads the
`HAS_TEXT` relation with
`neighbors(rule, direction="out", types=["HAS_TEXT"], as_of=effective, known_at=known_at)`.
An amendment or correction recorded after `known_at` does not change the result,
so an audit sees the rule as the firm would have read it that day. If the rule
had no recorded version by `known_at`, the corpus text applied (`basis: corpus`).
The result also gives the same date read with today's knowledge (`now`) and
`changed_since`.

`RuleHistory.timeline(pid)` lists what the graph recorded about a rule, oldest
first, from `graph.diff(since, entity=rule_id).timeline()`.

`GET /passages/p-time/replay?effective=2025-06-01&known_at=<a time before the circular was recorded>`:

```json
{
  "pid": "p-time",
  "effective": "2025-06-01T00:00:00Z",
  "known_at": "2026-12-14T18:09:52.898028Z",
  "basis": "corpus",
  "version": {"version": 1, "text": "A Payment Service User must notify the provider within 13 months.", "source": "original text", "...": "..."},
  "now": {"version": 2, "text": "A Payment Service User must notify the provider within 18 months.", "source": "Circular 7/2025", "...": "..."},
  "changed_since": true
}
```

`known_at` defaults to now. `GET /passages/{pid}/timeline` returns entries such as
`{"at": "...", "change": "relation_added", "version": 2, "effective_date": "2025-04-01T00:00:00Z", "source": "Circular 7/2025", "text": "..."}`.

`python -m niyam.temporal.demo` (or `make trust-demo`) ends with the replay step:

```text
7. Audit replay: the text in force on 2025-06-01, as known at two moments
   known before the circular was recorded: v1 (graph): A Payment Service User must notify the provider within 13 months of the debit.
   known now: v2 (graph): A Payment Service User must notify the provider within 18 months of the debit.
```

## Agent access (MCP)

`pip install -e ".[mcp]"` adds SelfGraph's MCP server (`selfgraph[mcp]`).
`make mcp` starts it over stdio, read-only, on the regulation namespace:

```bash
SELFGRAPH_STORE=hydradb SELFGRAPH_URI=bolt://127.0.0.1:7687 \
SELFGRAPH_AUTH=neo4j:<token> SELFGRAPH_NAMESPACE=niyam-regulations \
SELFGRAPH_READ_ONLY=1 uv run --extra mcp selfgraph mcp --read-only
```

Client configuration (Claude Desktop, Cursor or Claude Code `.mcp.json`):

```json
{
  "mcpServers": {
    "niyam-regulations": {
      "command": "uv",
      "args": ["run", "--extra", "mcp", "selfgraph", "mcp", "--read-only"],
      "cwd": "/path/to/niyam",
      "env": {
        "SELFGRAPH_STORE": "hydradb",
        "SELFGRAPH_URI": "bolt://127.0.0.1:7687",
        "SELFGRAPH_AUTH": "neo4j:<token>",
        "SELFGRAPH_NAMESPACE": "niyam-regulations",
        "SELFGRAPH_READ_ONLY": "1"
      }
    }
  }
}
```

What exists in the installed 0.3.0, checked with `selfgraph mcp --help` and the
server's tool list:

- `--read-only` (or `SELFGRAPH_READ_ONLY=1`) exists. It serves 30 of the 57 tools,
  with no insert, update, delete, merge or certify tool.
- `--namespace` (or `SELFGRAPH_NAMESPACE`) exists and sets the starting namespace.
- There is no namespace pinning in 0.3.0. `--pin-namespace`, `--no-pin-namespace`
  and tool profiles (`--tools`) are only on SelfGraph's main branch. In 0.3.0 a
  read-only server still serves `use_namespace`, so an agent can switch to
  another namespace in the same store, and `run_cypher`, which reads every
  namespace behind a keyword guard. For a hard limit, run it on a store, or with a
  database user, that holds only the regulation graph.
- Read-only tools include `check_readiness`, `retrieve`, `search`, `neighbors`,
  `find_path`, `get_relation`, `relation_evidence`, `relation_versions`,
  `list_decisions`, `graph_diff` and `check_citations`.

Checked on embedded Kuzu: a read-only server listed 30 tools, none of them a write
tool, and `relation_evidence` returned the citation evidence of a fixture edge.

## What was verified where

| Check | Where |
|---|---|
| Evidence on edges, upgrade of a graph without evidence, same edges, properties, revisions and times, idempotent repeat | embedded Kuzu (tests), full corpus on embedded Kuzu (timing above) |
| Evidence ids computed by the build match SelfGraph's | embedded Kuzu (tests) and read-only on the live node: relation ids match, and 512 of 512 sampled live edges are found to lack evidence, as expected before the rebuild |
| Readiness report | embedded Kuzu |
| Review, certification, decisions, queue | embedded Kuzu (tests) |
| Answer checks | unit tests, no store |
| Obligation extraction | fake LLM in tests; three passages live on the Claude CLI backend, stored in embedded Kuzu |
| Replay and timeline | embedded Kuzu (tests and demo) |
| MCP read-only server | embedded Kuzu |

Nothing in this work wrote to the live HydraDB node.

## Limits

- The live graph has no evidence until the build runs once more (see below).
- Readiness reads the whole namespace. Run it after a build, not per request.
- Reviews are not authenticated. The reviewer name is what the caller sends.
  Put the routes behind an identity check before real use.
- SelfGraph decision traces can be updated or deleted through the SDK. The
  certification marks on the edge keep their own history, but a strict audit
  trail needs an append-only copy outside the graph.
- A rejected edge stays in the graph and in retrieval. Rejection records the
  view of the reviewer; it does not remove the link.
- `niyam graph build --rebuild` deletes every entity in the namespace, which
  includes stored obligations and reviewers.
- `niyam graph stats` prints the live counts, which include obligation and
  reviewer types once some are stored.
- The figure check is lexical. It catches a wrong number, not a wrong meaning.
- Obligation extraction quality was checked on three passages only.
- Replay follows rule text versions. Citation edges are not versioned, so a
  replay does not show the citation graph as it stood on that date.

## For the integrator

1. Add evidence to the live graph. Stop the benchmark that reads the node first,
   then run `uv run niyam graph build` (not `--rebuild`). It verifies the stored
   facts (about 17 s on HydraDB before), finds the 14,134 citation edges without
   evidence, writes them again with evidence (same edges, properties and
   revisions), runs the readiness lint and saves it in
   `results/graph_stats.json`. The first HydraDB load took 189 s and the same
   upgrade took about as long as a full load on Kuzu, so expect about 3 to 6
   minutes. A second run should print "Stored facts match. No writes needed."
   and `lint unsupported_fact` should be 14,257.
2. Wire the answer check into `/ask`: call
   `niyam.trust.citation_check.check_answer(answer.text, retrieval)` and add the
   result to `AskResponse` as an optional field.
3. Dependencies: none new for the core. The optional `mcp` extra adds
   `selfgraph[mcp]`; `uv.lock` was updated for it.
