# HydraDB reads in Niyam

Niyam uses SelfGraph 0.3.0 to store passages and their relationships in
HydraDB 0.5.0. [GRAPH.md](GRAPH.md) describes the writer and the benchmark
retrievers. The new paths and counts are for inspection. They do not select
passages for an answer. No graph rebuild is needed.

## Try it

With the ADGM graph loaded, follow COBS 20.12.3 to 20.11.

```bash
src=ddd7b7c2-8a0a-43d4-ab4e-f9dec2d2b012
dst=de1cdc54-aed6-4399-a033-0c63575707ff
uv run niyam graph path "$src" "$dst"
uv run niyam graph path "$src" "$dst" --max-hops 2
uv run niyam graph dependents "$dst" --hops 3
uv run niyam graph most-cited --limit 3
uv run niyam graph export --out edges.jsonl
```

The first path gives the phrases "Rule 20.12.2", "Rule 20.12.1" and
"Rules 20.10 and 20.11". The second call reports `no path within 2 hops`.
Walking back from 20.11 finds 20.12.1, 20.12.2 and 20.12.3 at hops 1, 2 and 3.

## Queries and timings

These are single observations on 14 December 2026 against the local node
while it was also serving other reads. The graph had 13,015 passages and
14,134 current citations. Timings include decoding in Python. Bolt used an
open driver. The reports include the FastAPI TestClient request with the
backend loaded. The export includes CLI startup and writing the file.
The bookmark was `sgk:1:64656661756c74:64656661756c74:63656c6c2d30:98`.

The graph has been written since then. From about 00:06 to 00:13 IST on
15 December 2026, `niyam graph build` (without `--rebuild`) rewrote all 14,134
`REFERS_TO` edges to carry SelfGraph evidence records. That moved the bookmark
from 98 to 136. The edge set did not change, and retrieval Both@10 and
Recall@10 on the test split were the same afterwards (see
`results/test-answers.notes.md`, "Graph state"). The table below was measured
at bookmark 98, before that upgrade, and has not been measured again.

Some interactive reads were measured again at 02:41 IST on 15 December 2026, at
bookmark `sgk:1:64656661756c74:64656661756c74:63656c6c2d30:136`, one run each
with the same passages as the table. These times come from `graph_reads`: they
cover running the read and fetching its rows, not decoding the paths in Python,
so they are not exactly comparable with the table.

| Read | Rows from the node | Observed |
|---|---|---|
| Readiness, causal and strong | 0 | 1.07 ms and 4.65 ms |
| Edge query, four COBS passages | 8 outgoing, 3 incoming | 4.37 ms and 3.30 ms |
| `algo.SPpaths`, 20.12.3 to 20.11 | 2 paths, 1 kept | 4.00 ms |
| `algo.MSpaths`, all four passages | 6 paths | 6.17 ms |
| `algo.SSpaths`, 20.11, 3 hops | 9 paths, 3 rules kept | 5.15 ms |

The bookmark-98 measurements follow.

| Use | Query or operation | Observed |
|---|---|---|
| Bolt readiness and consistency | `MATCH (a:Entity {id: 0}) RETURN a.id AS ready LIMIT 1` | causal 1.41 ms, strong 18.03 ms |
| Answer evidence and reverse lookup | Edge query below, four COBS passages | 8 outgoing in 5.12 ms, 3 incoming in 3.47 ms |
| Shortest paths | `algo.SPpaths` below, 20.12.3 to 20.11 | 1 path in 3.34 ms |
| Connections among sources | `algo.MSpaths` below, all four passages | 6 paths in 3.05 ms |
| Dependents | `algo.SSpaths` below, 20.11 | 3 passages in 3.48 ms |
| Most cited | Citation query below with `RETURN b.sid AS sid, count(*) AS n ORDER BY n DESC, sid LIMIT 100` | first 3,528.99 ms, cached 2.33 ms |
| Rulebook counts | Citation query with `RETURN a.name AS src, b.name AS dst, count(*) AS n` | first 4,263.66 ms, cached 2.13 ms |
| HTTP NDJSON export | Citation query with `RETURN r.fa AS src, r.tb AS dst, r.doc AS doc` | 14,134 distinct pairs in 6.546 s |
| Admin probes | `GET /readyz`, `GET /metrics` | 200 in 2.92 ms and 3.10 ms |
| Build check and stats | `MATCH (a:Entity) WHERE NOT a.ns <> $ns RETURN a.id AS iid, a.type AS kind` | 13,117 entities in 1,424.66 ms |
| Stored entities | `MATCH (n:Entity) WHERE n.id IN $ids AND NOT n.ns <> $ns RETURN n.sid AS sid, n.doc AS doc` | 256 rows in 38.20 ms |
| Stored relationships | Batch query below, first 256 entities | 515 kinds in 161.53 ms, full rows in 103.71 ms |

SelfGraph writes and rule history use the SDK. These checks made no writes.
For the SDK operations and prior build measurements see [GRAPH.md](GRAPH.md)
and [API.md](API.md#rule-history).

### Directed paths

`$s` and `$t` are SelfGraph integer keys for `passage:<pid>` in the
`niyam-regulations` namespace. For the set query, replace each example list
with the same list of validated passage IDs.

```cypher
CALL algo.SPpaths({sourceNode: $s, targetNode: $t, relTypes: ['RELATES'],
  relDirection: 'outgoing', maxLen: $hops, pathCount: $limit})
YIELD path, pathWeight RETURN path, pathWeight

CALL algo.MSpaths({sourceLabel: 'Passage', sourceProperty: 'sid',
  sourceValues: ['passage:<pid>', 'passage:<pid>'],
  targetValues: ['passage:<pid>', 'passage:<pid>'],
  relTypes: ['RELATES'], relDirection: 'outgoing', maxLen: 3,
  pathCount: 1, pairwise: false, resultLimit: 2500})
YIELD path RETURN path

CALL algo.SSpaths({sourceNode: $t, relTypes: ['RELATES'],
  relDirection: 'incoming', maxLen: $hops, pathCount: 10000})
YIELD path RETURN path
```

The incoming walk returns whole paths in one call. We make no speed claim
over the loop used by `/impact`. Niyam reverses the returned relationship
order so a reviewer can read each citation from its source to its target.
For the four most cited passages, counts at all three hops matched a
breadth-first walk of the exported edges.

### Edges and counts

The edge query uses the pattern `() -[r:RELATES]->(a:Entity)` for incoming
edges. The other fields stay the same.

```cypher
MATCH (a:Entity)-[r:RELATES]->()
WHERE a.id IN $ids AND NOT r.ns <> $ns AND NOT r.is_current <> true
  AND NOT (NOT r.etype IN $types)
RETURN r.fa AS src, r.tb AS dst, r.etype AS kind, r.doc AS doc
```

The batch query omits the last condition on `r.etype`. Stats return only
`r.etype AS kind`. The reports and export use the following common query
with the return clause from the table.

```cypher
MATCH (a:Passage)-[r:RELATES]->(b)
WHERE r.etype = 'REFERS_TO' AND r.ns = $ns AND r.is_current = true
```

The most cited passage had 68 incoming citations. The grouped rulebook
query produced 14,014 pairs of passage names. Niyam sums the counts by the
document number at the start of each name. The 178 document pairs accounted
for all 14,134 edges, including 565 from document 27 to 17. Counts include
citations within a document. Both reports are JSON snapshots under
`NIYAM_CACHE_DIR` (default `.cache`). Each keeps its own read bookmark.
Run `uv run niyam graph most-cited --refresh` after changing the graph to
replace both snapshots. Cache hits do not check for newer writes.

## Reads behind each answer

Every `/ask` response lists the HydraDB reads made for it in `graph_reads`,
and returns a `request_id`. See [API.md](API.md#post-ask) for the fields.

- **Correlation ids.** `/ask` makes one id per request (uuid4 hex). Every Bolt
  read for that request carries Bolt transaction metadata
  `hydradb.correlation_id` set to the id and `hydradb.caller.step` set to a
  short form of the read's label, for example `links-among-cited-rules`.
  Reads outside `/ask` (CLI, graph routes, reports) send no correlation tags.
  A strong read also keeps `hydradb.consistency: strong`.
- **What is recorded.** For each read that returned: a plain label, the kind
  (`cypher`, `algo.MSpaths`, `algo.SPpaths`, `algo.SSpaths`), the time to run
  it and fetch its rows, the number of rows or paths the node returned, the
  consistency mode, the bookmark after the read and the correlation id. The
  record is made in `HydraBackend.query` through `capture_reads`, so the
  retrievers are unchanged.
- **What is not recorded.** Reads that fail are not listed; the failure shows
  in `degraded_reasons`. The readiness probe made when a backend is first
  opened is not listed. HTTP reads (the citation export) send no correlation
  header.
- **Metadata does not change rows.** On 15 December 2026 at bookmark 136,
  `graph` and `graph_adaptive` returned the same top 10 passage ids, in the
  same order, for 25 ObliQA-XRef dev questions with and without the tags
  (50 of 50 rankings, 100 tagged reads).
- **Not verified.** The node accepts the metadata: every tagged read
  succeeded. Whether it stores the id cannot be seen here. HydraDB's
  failed-query telemetry, where the id would appear, needs the
  `query-telemetry` build feature and a receiver. No receiver is set up for
  this node, so this was not checked. The id lets Niyam's own record be
  matched with the node's telemetry when that is set up. It is not proof that
  the node logged the read.

## Corpus coverage note

`/ask` also returns `coverage`: question words that occur in no passage of the
corpus, for example `GST` and `Mumbai`. It is a word lookup in a vocabulary
built once from the corpus text, so it needs no HydraDB read and has no
threshold. SelfGraph's `check_answerable` does a richer check, but on this
HydraDB namespace it did not finish in 120 seconds for one question, because it
reads every entity and relation in the namespace. So it is not run per request.

## Operations

- Set `NIYAM_HYDRADB_TIMEOUT_SECONDS` in the process environment to change
  the 2 second deadline on each interactive Bolt read. Counts, verification
  batches and export allow 30 seconds. A 1 ms Bolt query returned
  `Transaction.Terminated` with a timeout message. A 2 second HTTP scan
  returned 408 with `query_timeout`. With a 1 ms deadline and a stub answerer,
  `/ask` switched to BM25, reported a timeout and left the bookmark null.
- `HydraBackend.query` consumes each result before reading
  `session.last_bookmarks()`. The stamp is local to the request. Use
  `read_query(cypher, consistency="strong")` for Bolt reads following a write.
  This sets `hydradb.consistency` in the query metadata. The rule history
  owner still needs to apply it to the separate SelfGraph store's reads
  after writes. Normal reads use the causal default.
- Export posts to `/v1/graphs/default/query` at `NIYAM_HYDRADB_HTTP_URL`
  (default `http://127.0.0.1:8443`). It uses the configured bearer token,
  `X-Graph-Namespace: default`, cell `cell-0` and `Accept: application/x-ndjson`.
  It decodes each typed row and replaces the destination only after the
  summary says `has_more: false`. Each line includes both passage IDs,
  relation, citation, evidence, resolver and confidence.
- `NIYAM_HYDRADB_ADMIN_URL` defaults to `http://127.0.0.1:9090`. The admin
  endpoints have separate 400 ms timeouts. Compose checks readiness with
  Bash, disables usage reporting and sets a 32 MiB Rust stack when the
  service is next created.

## One database per regulator or customer

Set `NIYAM_HYDRADB_DATABASE` before starting a process to select a provisioned
database for Bolt citation reads. Leave it unset to use the driver's default.
The analytics cache key includes the database. HTTP export uses that name as
the graph ID under the default HTTP namespace. Use a matching corpus directory
and credentials for each deployment. The SelfGraph namespace for passages
remains `niyam-regulations`.

This is a read setting. The graph build command rejects a non-default database
because the writer still targets the default. The separate history store does
not use this setting. Admin metrics describe the node. The setting alone does
not provide tenant isolation.

A Bolt read of `MATCH (a:Passage) WHERE a.id IN $ids RETURN a.sid AS sid`
returned the same passage and bookmark with no database (1.76 ms) and
`default` (1.18 ms). Bolt rejected `niyam-regulations` as an unknown database.
HTTP returned 403 for that alternate graph ID and for that alternate namespace.
There was no second populated database available to test.

## Limits we hit

- On a local directory store, HydraDB 0.5.0 accepts writes only while the node that created the store runs. After a restart, every write fails (`object store error: Operation put_opts with mode PutMode::Update not yet implemented by LocalFileSystem`; Bolt reports "internal query execution error"), while reads keep working. The hosted service therefore empties the store on each start and rebuilds the graph, about 10 minutes including the demo seed ([DEPLOY.md](DEPLOY.md)). Object storage was not tried.
- SelfGraph uses `RELATES` for many logical types. Of nine incoming paths
  to 20.11, six included `PART_OF`. The procedures select candidates before
  Niyam checks each hop for namespace, current status and `REFERS_TO`.
  A discarded candidate can hide a valid alternative. A bounded search
  cannot establish that two rules have no connection.
- Incoming paths arrive in walk order. Bolt's raw path objects keep the
  relationship properties needed to check and orient each step.
- `MSpaths` rejected a parameter for `sourceValues` with
  `sourceValues must be a list of strings`. Only canonical UUID output
  goes into the literal lists.
- `a.document_id` was null on a passage and the server rejected
  `split(a.name, ' ')[0]` in the return clause. The document report depends
  on the passage naming convention in the SelfGraph writer.
