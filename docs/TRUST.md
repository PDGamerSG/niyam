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
| Change impact report | `algo.SSpaths` (through `dependents`), decision traces, `relations.iterate`, `relations.list` | `trust/impact.py`, `GET /passages/{pid}/impact-report` |
| Applicability register | `decisions.create`, `decisions.update(status=)`, `decisions.iterate(status=)` | `trust/applicability.py`, `GET /applicability` |
| Watchlist | `preferences.create`, `preferences.update`, `preferences.versions` | `trust/watchlist.py`, `GET /watchlist` |
| Agent access | `selfgraph mcp --read-only`, over stdio or streamable HTTP with a bearer token | `make mcp`, `make mcp-http` |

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

`niyam.trust.citation_check.check_answer(answer, retrieval, question=None)` is a
pure function with no model call. `retrieval` is the `Retrieval` the answer was
written from (its passages are P1, P2, ... in order), a list of passages, or a
mapping from the number to the passage. `question` defaults to the question of a
`Retrieval`.

1. The answer is read the way a person reads it. Markdown bold, emphasis, code
   marks, heading marks, bullets and list numbers ("3.", "(b)", "**2.**") are
   taken off. Tags that point into a passage, such as [P4(b)], [P2a],
   [P1(b), P2(c)] or [P4, Rule 19.2.8], become [P4], [P2], [P1, P2] and [P4].
   List items with no tag take the tags of the line that introduces the list
   when that line ends with a colon ("... the following [P4]:").
2. The tags become [1] and [1, 3], and each passage becomes a numbered record
   with its document and passage number as a header. SelfGraph's
   `check_citations` then reports tags that point at no passage, sentences with
   no tag, and cited sentences with a name or number that none of their cited
   passages hold. `selfgraph_ok` keeps its raw verdict.
3. SelfGraph checks every capitalized word. A word is not treated as a name when
   it is capitalized only by its place: it opens the sentence, a clause after a
   colon, semicolon, dash or bracket, or a short heading before the first colon
   ("Timing and scope: ..."). Reference labels ("Rule", "Section", "Step"),
   passage names ("P3"), the market and its regulator ("ADGM", "FSRA",
   "Regulator") and rulebook short names ("COBS", "MKT", "APP") are not names
   either. An acronym counts as held when capitalized words in the cited
   passages spell it ("Recognised Investment Exchange" for RIE), or when the
   answer defines it ("volume-weighted average price (VWAP)"). A number
   SelfGraph split off ("3.8.1" is 3, 8 and 1) is read whole and checked against
   the passages that sentence cites.
4. A strict figure check. SelfGraph 0.3.0 splits words at the decimal point, so it
   accepts "1.25%" against a passage that says "25.1%". This check keeps whole
   numbers, percentages ("25.1%", "25.1 per cent"), time periods ("13 months",
   "thirty (30) days", "13-month", "two-monthly") and rule numbers
   ("Rule 19.17.1(a)", "Section 3.2"), and reports each one that no cited
   passage holds as `unsupported_figures`. Details:
   - A rule number also matches the passage number of a cited passage.
     "19.17.1(a)" is backed by "19.17.1(a)", by a part of it, or by a plain
     "19.17.1", but not by "19.17.1(b)" alone.
   - "5 days" is backed by "5 business days" (less precise, not wrong).
     "5 business days" is not backed by "5 days".
   - "15%" is backed by "15" in a passage that has a "(%)" column heading.
   - Numbers that order the answer itself ("Step 2", "items 1 and 2",
     "(1) ... and (2) ...") are not figures.
   - A passage named in the text ("P1 gives 13 months") counts as cited.
   - A sentence about what the passages lack ("Rule 9.3.16 is not in the
     passages") is read against every retrieved passage, not only the cited ones.

### Verdict

| `level` | When | `ok` |
|---|---|---|
| `fail` | an unsupported figure, an unsupported cited sentence, a tag that points at no passage, or an answer that cites nothing | false |
| `review` | only warnings (below) | true |
| `pass` | nothing found, or only `sources` warnings | true |

`warnings` lists findings that are probably not errors:

| `kind` | What |
|---|---|
| `uncited` | a sentence with no tag. Also listed in `uncited_sentences`, as before. |
| `sources` | a sentence about what the passages say or lack, or one that names a passage ("P3 includes ...") |
| `name` | a cited sentence whose passages hold at least 60% of its words, with capitalized terms (`terms`) that the cited passages lack but another retrieved passage or the question holds |
| `example` | a plain number in a made-up example ("For example, on a balance of 1,000,000 ...") that no cited passage holds |

These are not reported as claims at all: headings (a line starting with "#", a
bold line, a bold lead-in, an untagged line ending with a colon), fragments of
fewer than three words, and an untagged sentence whose words are at least 80%
words of the question.

What still fails, on purpose (see `tests/trust/test_trust_citation_check.py`):
a changed figure, period, percentage or rule part; a name that no retrieved
passage holds ("Acme"); a sentence that cites a passage holding less than 60% of
its words; a tag that points at no passage.

All existing fields stay with the same meaning. `level` and `warnings` are new.
`/ask` returns them in `citation_check`. `POST /answers/check` is declared with
`response_model=CitationCheck`, so it drops the two new fields until the route
declares `AnswerCheck` (one line in `api/routes_trust.py`).

`POST /answers/check`:

```json
{
  "answer": "The user must notify the provider within 13 months [P1]. The fee is 1.25% [P1]. See [P2].",
  "cited": [{"pid": "p-time"}]
}
```

`cited[i].n` is the number the answer uses for that passage. It defaults to the
place in the list. `check_answer` returns:

```json
{
  "ok": false,
  "selfgraph_ok": false,
  "unsupported_sentences": [
    {"sentence": "The fee is 1.25% [P1].", "cited": ["P1"], "missing": ["25"]}
  ],
  "unknown_citations": ["P2"],
  "uncited_sentences": [],
  "unsupported_figures": [
    {"figure": "1.25%", "kind": "percentage", "sentence": "The fee is 1.25% [P1]."}
  ],
  "level": "fail",
  "warnings": []
}
```

`/ask` runs this check on every answer and returns it as `citation_check`. An
answer that cites nothing does not pass.

### Measured on recorded answers

`scripts/measure_citation_check.py` runs the check on every recorded test answer
the judge marked correct (`results/runs/test-answers`, 1,990 answers over the
five pipelines). It rebuilds the passages each answer saw from the recorded pids,
in the recorded order, which is how `/ask` numbers them. It also builds two kinds
of broken answer: one figure that a cited passage holds changed to a value no
retrieved passage holds (13 to 14, 3.8.1 to 3.8.2, 15,000 to 16,000), and the
same answer checked against the passages of another question. The dev split has
no recorded answers.

The fixes below came from reading the failures in these same answers, so the
rates are measured in sample and are likely better than on answers the check has
not seen. The check does not feed any retriever, prompt or benchmark number.

```bash
git show origin/main:src/niyam/trust/citation_check.py > /tmp/citation_check_main.py
NIYAM_DATA_DIR=/path/to/data uv run python scripts/measure_citation_check.py \
    --runs /path/to/results/runs/test-answers \
    --retrievers graph hybrid graph_hybrid bm25 vector \
    --baseline /tmp/citation_check_main.py
```

Correct answers the check fails (false negatives):

| Pipeline | Correct answers | Fail on main | Fail now | Now pass / review |
|---|---|---|---|---|
| graph | 446 | 343 (76.9%) | 88 (19.7%) | 52 / 306 |
| hybrid | 380 | 285 (75.0%) | 77 (20.3%) | 49 / 254 |
| graph_hybrid | 445 | 333 (74.8%) | 98 (22.0%) | 52 / 295 |
| bm25 | 368 | 266 (72.3%) | 72 (19.6%) | 45 / 251 |
| vector | 351 | 271 (77.2%) | 77 (21.9%) | 41 / 233 |
| all | 1,990 | 1,498 (75.3%) | 412 (20.7%) | 239 / 1,339 |

Broken answers still caught (`ok` false):

| Broken answers | On main | Now |
|---|---|---|
| one figure changed (1,641) | 1,641, of which 1,635 report the changed figure | 1,631 (99.4%), of which 1,623 report the changed figure |
| passages of another question (1,990) | 1,988 | 1,984 (99.7%) |

On main almost every broken answer fails, but so do three of four correct ones,
so a failure says little. The 10 changed figures that now pass are a changed rule
part in a line whose passages name the plain rule ("4.3.1(14)" where a passage
says "Rule 4.3.1"), and figures in sentences with no tag that a passage of the
answer still holds. Most `review` answers are there only because of a sentence
with no tag.

Why the check on main failed correct answers (number of the 1,498 failing answers
with at least one such finding): a plain number no cited passage holds in 962,
most of them list numbers ("3.", "**4.**") and digits inside tags such as
[P4(2)]; sentence openers and heading labels read as names ("Because" 124,
"Separately" 118, "Second" 52, "First" 49, "Timing" 41, "Note" 39); acronyms the
passages spell out ("RIE" 88, "MTF" 55); the regulator's name ("Regulator" 48);
and passage names in the text or in tags such as [P1(b)] ("P1" 43).

What still fails a correct answer, by hand on a sample: sums the answer worked
out itself ("$48,000 plus $1,000 for each Cell"), section numbers from outside the
passages ("section 258 of the FSMR"), defined terms that no retrieved passage
holds, and a figure taken from one passage but cited to another. These are claims
the cited passages do not hold word for word, so the check reports them.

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

Client configuration for any MCP client that starts servers over stdio:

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

### Over HTTP with a bearer token

SelfGraph 0.3.0 can also serve the same tools over streamable HTTP at `/mcp`.
`make mcp-http` starts it read-only on the regulation namespace:

```bash
export NIYAM_MCP_TOKEN=$(openssl rand -hex 32)
make mcp-http      # http://127.0.0.1:8765/mcp
```

- It refuses to start when `NIYAM_MCP_TOKEN` is unset or shorter than 16
  characters.
- The token reaches SelfGraph as `SELFGRAPH_MCP_TOKEN`, not as `--token`, so it does
  not show in the process list.
- It binds to 127.0.0.1 by default. `NIYAM_MCP_HOST` and `NIYAM_MCP_PORT` change the
  address and port (default 8765).
- It reads the same `NIYAM_HYDRADB_URI`, `NIYAM_HYDRADB_USER` and
  `NIYAM_HYDRADB_TOKEN` as `make mcp`.

Every request must send `Authorization: Bearer <token>`. Client configuration for
an MCP client that connects over HTTP (Claude Code reads `${NIYAM_MCP_TOKEN}` from
the environment in `.mcp.json`):

```json
{
  "mcpServers": {
    "niyam-regulations": {
      "type": "http",
      "url": "http://127.0.0.1:8765/mcp",
      "headers": {"Authorization": "Bearer ${NIYAM_MCP_TOKEN}"}
    }
  }
}
```

or from the command line:

```bash
claude mcp add --transport http niyam-regulations http://127.0.0.1:8765/mcp \
    --header "Authorization: Bearer $NIYAM_MCP_TOKEN"
```

Checked against the local HydraDB node, read-only, with curl and with the `mcp`
Python client (2.3.0):

```text
no token                 HTTP 401  {"error":"a valid bearer token is required"}
                                   www-authenticate: Bearer
wrong token              HTTP 401  {"error":"a valid bearer token is required"}
right token, Host: example.com
                         HTTP 403  {"error":"the Host header must name a loopback address"}
right token, initialize  HTTP 200  mcp-session-id: ...
tools/list               30 tools: check_answerable, check_citations, check_readiness,
                         code_impact, draft_schema_from_tables, entity_evidence,
                         entity_merges, find_entities, find_path, get_decision,
                         get_entity, get_preference, get_relation, get_schema,
                         graph_diff, list_decisions, list_entities, list_namespaces,
                         list_preferences, list_relations,
                         maintenance_duplicate_entities, neighbors,
                         preference_versions, relation_evidence, relation_versions,
                         retrieve, run_cypher, search, suggest_schema, use_namespace
mcp client, no token     refused: MCPError Server returned an error response
mcp client, with token   30 tools, no insert, update, delete, certify or create tool
  neighbors(passage 4 1.2.2, in, REFERS_TO)
                         4 1.2.3, 4 10.2.1.Guidance, 4 3.2.2, 4 7.1.2
```

The four citing passages match the first hop of the impact report for the same
rule. The scripts used are plain JSON-RPC `initialize`, `notifications/initialized`
and `tools/list` calls; no tool that writes was called.

Limits of the HTTP mode in 0.3.0:

- One shared bearer token. There are no users, scopes, expiry or rate limit, and
  no OAuth. Anyone with the token has every read tool.
- Plain HTTP. There is no TLS option. To serve other machines, set
  `NIYAM_MCP_HOST=0.0.0.0` and put a TLS proxy in front.
- On a loopback address the server also refuses a `Host` or `Origin` header that
  does not name a loopback address (403, its guard against DNS rebinding). So a
  proxy or tunnel in front of a 127.0.0.1 server must pass `Host: 127.0.0.1`, or the
  server must bind to a non-loopback address, where these header checks are off and
  only the token is checked.
- The read-only limits above still hold: `use_namespace` can switch to another
  namespace on the same node (such as `niyam-rules`), and `run_cypher` reads every
  namespace. Its write guard is a keyword scan, which SelfGraph itself calls "a
  guard, not a sandbox". For a hard limit, give the server a HydraDB user that can
  only read, on a node that holds only the regulation graph.
- `check_answerable` and `check_readiness` are served but read a lot. Readiness
  reads the whole namespace; `check_answerable` timed out on HydraDB before.

## What was verified where

| Check | Where |
|---|---|
| Evidence on edges, upgrade of a graph without evidence, same edges, properties, revisions and times, idempotent repeat | embedded Kuzu (tests), full corpus on embedded Kuzu (timing above) |
| Evidence ids computed by the build match SelfGraph's | embedded Kuzu (tests) and read-only on the live node: relation ids match, and 512 of 512 sampled live edges are found to lack evidence, as expected before the rebuild |
| Readiness report | embedded Kuzu |
| Review, certification, decisions, queue | embedded Kuzu (tests) |
| Answer checks | unit tests, no store; the recorded test answers with `scripts/measure_citation_check.py` |
| Obligation extraction | fake LLM in tests; three passages live on the Claude CLI backend, stored in embedded Kuzu |
| Replay and timeline | embedded Kuzu (tests and demo) |
| MCP read-only server | embedded Kuzu (stdio); local HydraDB node, read-only (HTTP with token) |
| Change impact report | unit tests (MemoryBackend, embedded Kuzu); local HydraDB node, read-only |
| Applicability register and watchlist | embedded Kuzu and MemoryBackend (tests); local HydraDB node, read-only: a live passage has the current `PART_OF` relation that an assessment uses as its step |

Nothing in this work wrote to the live HydraDB node.

## Change impact report

`GET /passages/{pid}/impact-report` lists what to re-check after a rule changes: the
rules that cite it within 1 to 3 hops, the review of each citation edge on their
paths, the obligations stored on the rule and on each dependent, and the amendments
recorded for any of them. `format=markdown` returns the same as a printable memo.
It only reads. See [API.md](API.md#change-impact-report) for the fields.

- Dependents come from `dependents(pid, hops)`, which is `algo.SSpaths` on HydraDB.
  Each dependent keeps its shortest path to the rule.
- The review of an edge is the latest decision trace written by
  `niyam trust review`. A certification made outside Niyam, with no decision
  trace, is not shown.
- Obligations are read with one `FROM_PASSAGE` lookup per passage. Reading every
  `Obligation` entity by type took 10 s on the local node; the lookups take about
  6 ms a passage.
- Changes are amendments recorded by `RuleHistory`, by effective date from `since`.
  The corpus text that the history stores as version 1 is not listed as a change.

On the local node, the most cited rule (document 28, passage 7.2.1, cited directly by 68 passages) has 116
dependents within 3 hops, and the report took 0.53 s.

## Applicability register

For each rule, a named reviewer records whether it applies to the firm: "applies",
"does_not_apply" or "partly", with a rationale. The routes are in
`src/niyam/api/routes_applicability.py`; see
[API.md](API.md#applicability-register-and-watchlist) for the bodies.

Each assessment is a SelfGraph decision trace in the regulation graph:

| Trace field | Value |
|---|---|
| `id` | `decision:applicability-<random hex>` |
| `steps` | the passage's `PART_OF` relation, then the obligation's `FROM_PASSAGE` relation when `obligation_id` is given |
| `actor_entity` | the `Reviewer` entity, created on first use |
| `summary` | the verdict |
| `rationale` | the reason the reviewer gave |
| `event_time` | when the assessment was made |
| `status` | `active`, `completed` or `reversed` |

A decision step has to be a stored relation. Every passage has exactly one
`PART_OF` relation (to its parent passage or its document), so that is the step
that ties the trace to the rule.

- **Supersede.** A new assessment of a rule marks the active one `completed` with
  `decisions.update(status="completed")`. The new trace's title ends with
  `; supersedes <old id>`, so the link is stored in the graph. Reading it back,
  the old one has `superseded_by` and the new one has `supersedes`.
- **Withdraw.** `withdraw` marks the active assessment `reversed`. Who withdrew it
  and why are written as a second trace, `decision:applicability-withdrawal-...`,
  with summary `withdrawn` and the same steps. The original rationale is kept.
  Nothing is deleted.
- **Register.** The active assessment of every assessed rule, read with
  `decisions.iterate(status="active")`. Filters: verdict, reviewer (part of the
  name, any case) and document (a rulebook name such as `COBS`, from
  `niyam.graph.aliases`, or a document id). Counts by verdict and of stale items
  are over the listed items. A rule whose last assessment was withdrawn is not in
  the register.
- **Stale flag.** An assessment is stale when the rule changed after it was made.
  The check reads the rule history (`RuleHistory.history`): an amendment
  (version 2 or later) recorded after the assessment makes it stale, and
  `stale_reason` names the version and its source. Amendments live in the rule
  history namespace, not in the regulation graph, so SelfGraph's
  `stale_decision_step` lint does not see them. The flag also applies the same test
  as that lint: a step relation that is no longer current (for example after a
  graph rebuild) makes the assessment stale. If the rule history cannot be opened,
  only the second test runs and the response says `amendments_checked: false`.
- **Export.** `GET /applicability/export?format=csv|markdown` returns the register
  as a file, with the same filters.

## Watchlist

A reviewer watches rules and sees what changed in them, and in the rules that cite
them, since a date. The web app does not use it yet.

- Storage: one SelfGraph preference per reviewer and rule. Subject: the
  `Reviewer` entity. Key: `watches`. Value: the `Passage` entity. Properties:
  `pid`, `watching`, `watched_at`, `removed_at`. The id is SelfGraph's derived
  preference id, so watching a rule twice finds the same record.
- Removing a rule writes a new version with `watching: false`
  (`preferences.update`). `preferences.versions(id)` keeps every version.
- Changes are amendments from `RuleHistory.changes`, by the time they were recorded
  (default) or by effective date, from `since` or from when the rule was put on
  the list. Dependents are the rules that cite the watched rule within 1 or 2 hops,
  from `GraphBackend.dependents`. Only dependents with a change are listed, with
  their count.

## Demo data on the hosted service

The hosted service seeds a small set of demo records so the register, review,
obligation, change and watchlist pages are not empty. They are fictional and
labelled:

- Applicability assessments of 25 real rules (COBS, AML, FEES, PRU and GEN) for
  "Example Pay Ltd (fictional demo firm)", an ADGM payment services and e-money
  firm with no retail investment business. Two are superseded by a later
  assessment and one is withdrawn, so the history shows. Each rationale starts
  with "Demo data, not a real assessment."
- 13 reviews of citation links from the review queue: the least certain links
  (rulebook-level citations) and some section links. Approved when the evidence
  names the cited rule, rejected when it names a different one. Each note starts
  with "Demo review, not a real decision."
- 12 obligations of 10 assessed rules. They were extracted once with the LLM and
  saved in `src/niyam/demo/seed.json`, so seeding makes no model call. The quote
  check still runs when they are stored. The quotes are real rule text.
- 3 amendments, each with the source "Simulated circular for the demo (not a real
  ADGM amendment)". One amends a rule after its assessment, so that assessment
  shows as stale.
- A watchlist for 2 reviewers covering 5 rules.
- Every reviewer name ends with " (demo)".

`niyam demo seed` writes them through the same functions the API routes use. It
looks each record up first, so a second run writes nothing and lists what it
skipped. A rule or link that is not in the graph is skipped with a note. Use
`--local DIR` to seed embedded Kuzu graphs instead of HydraDB.

In the single-container deployment (`deploy/single.Dockerfile`) the entrypoint runs
it after the graph build when `NIYAM_SEED_DEMO=1`, which the image sets. The output
goes to `/var/niyam/demo-seed.log`, and a failure does not stop HydraDB or the API.
To turn it off, set `NIYAM_SEED_DEMO=0` on the service. Records already written stay
until the graph is rebuilt on a fresh disk.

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
- The answer check cannot verify arithmetic. A total the answer worked out itself
  fails unless it sits in a made-up example. A wrong amount inside a made-up
  example is only a warning.
- A word that only opens a sentence is never treated as a name, so an invented
  one-word name at the start of a sentence ("Acme must ...") is not caught.
- Obligation extraction quality was checked on three passages only.
- Replay follows rule text versions. Citation edges are not versioned, so a
  replay does not show the citation graph as it stood on that date.
- The applicability register and the watchlist read every active decision trace
  or every `watches` preference on each request. That is fine for hundreds of
  assessments; a large register would need an index or a cache.
- Like reviews, assessments and watches take the reviewer name from the request.
  The API key protects the write routes, not who the reviewer is.
- `niyam graph build --rebuild` deletes every entity in the namespace, including
  Reviewer entities. Assessments and watches point at those entities and at
  `PART_OF` relations, so after a rebuild they should be checked (this was not
  tested).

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
2. The answer check is wired into `/ask` (done). `/ask` already returns the new
   `level` and `warnings` in `citation_check`. Two small changes outside the
   trust files are still open:
   - `POST /answers/check` drops them until `api/routes_trust.py` declares
     `response_model=AnswerCheck` (import it from `niyam.trust.citation_check`).
   - The web app's answer check panel (`web/src/pages/workspace.tsx`) shows
     "need checking" whenever any list is not empty. It should read `level`:
     "pass" as checked, "review" as notes, "fail" as failed, and show
     `warnings` as notes rather than problems.
3. Dependencies: none new for the core. The optional `mcp` extra adds
   `selfgraph[mcp]`; `uv.lock` was updated for it.
