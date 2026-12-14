# Keystone and bridge rules

Niyam ranks ADGM rules by their place in the citation graph with HydraDB's own graph
algorithms: `algo.degree`, `gds.graph.project`, `gds.pageRank.stream` and
`gds.betweenness.stream`. The results are saved as a snapshot and served by
`GET /rules/centrality`.

## What the measures mean for a compliance team

- **In-degree (most cited).** How many rules cite this rule directly. A change to a
  rule with a high in-degree reaches many rules in one step.
- **Keystone rules (PageRank).** A rule scores high when it is cited by rules that are
  themselves cited a lot. A change to a keystone rule spreads furthest through chains
  of citations, not only one step. FSMR Schedule 1 has 39 direct citations, fewer than
  three other rules, but the top PageRank.
- **Bridge rules (betweenness).** A rule scores high when many of the shortest citation
  chains between other rules pass through it. Bridge rules often join two rulebooks or
  two parts of one. After a cross-rulebook amendment, check the bridge rules first: a
  wrong reading there breaks the link between the two sides. Most bridge rules have a
  low in-degree, so a most-cited list does not show them.

Each list shows all three numbers side by side, so a reader can see where they differ.

## Why a separate citation type on a scratch node

SelfGraph stores every relation as one physical type, `RELATES`, with the logical type
(`REFERS_TO`, `PART_OF`, `DEFINES`, `USES_TERM`, review types) in the `etype` property.
HydraDB's `algo.degree` and GDS calls filter by physical type only. On `RELATES` they
would count hierarchy and term edges as citations.

So the command copies the current `REFERS_TO` pairs between passages into a separate
HydraDB node as `(:Passage {sid})-[:CITES]->(:Passage {sid})`, and runs the algorithms
there. The main node, which holds the published graph, is only read. Nothing is written
to it.

The write uses HydraDB's documented batch shapes, 1,000 rows a request:

```cypher
UNWIND $rows AS row MERGE (n {id: row.id}) SET n:Passage, n.sid = row.sid
UNWIND $rows AS row CREATE (a {id: row.src})-[:CITES]->(b {id: row.dst})
```

Labels are written first. Node ids are the same integer keys SelfGraph uses on the
main node. HydraDB removes duplicate edges on (source, target, type), so a second run
adds nothing.

## Commands

Start a scratch node from the same image, with its own name, its own temporary storage
and different host ports. GDS reads only index generations that HydraDB's separate
`graph-indexer` process publishes. The `graph-node` process alone never publishes them,
so start the indexer in the same container.

```bash
openssl rand -hex 32 > /tmp/scratch-token
docker run -d --name niyam-scratch-gds --memory 1536m \
  -p 127.0.0.1:17687:7687 -p 127.0.0.1:18443:8443 -p 127.0.0.1:19090:9090 \
  --tmpfs /data:rw,size=1g,mode=1777 -v /tmp/scratch-token:/run/secrets/auth-token:ro \
  -e CLOUD_PROVIDER=local -e LOCAL_PATH=/data -e GRAPH_SLATE_DB_CACHE_BYTES=67108864 \
  -e GRAPH_NAMESPACE=default -e GRAPH_ID=default -e GRAPH_CELL_ID=cell-0 \
  -e GRAPH_CELLS=cell-0 -e GRAPH_NODE_ID=node-0 \
  -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:17687 \
  -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:17687 \
  -e GRAPH_AUTH_TOKEN_FILE=/run/secrets/auth-token -e GRAPH_ALLOW_PLAINTEXT=true \
  -e GRAPH_USAGE_REPORT_ENABLED=false -e RUST_MIN_STACK=33554432 \
  ghcr.io/hydra-db/hydradb:0.5.0
docker exec -d niyam-scratch-gds /usr/local/bin/graph-indexer

NIYAM_SCRATCH_TOKEN=$(cat /tmp/scratch-token) uv run niyam graph centrality \
  --scratch-uri bolt://127.0.0.1:17687 --out results/centrality.json
cp results/centrality.json src/niyam/graph/centrality.json

docker rm -f niyam-scratch-gds
```

The command refuses a scratch URI equal to `NIYAM_HYDRADB_URI`. Options:
`--sampling-size` (betweenness sources; default every passage, which is exact),
`--expect` (expected `CITES` count, default 14,134), `--wait` (seconds to wait for the
first `CITES` index generation, default 180) and `--check-only` (rerun only the
`algo.degree` check against an existing snapshot).

The API reads `src/niyam/graph/centrality.json`, which ships inside the Python package.
The deployment images copy `src/` but not `results/`. Set `NIYAM_CENTRALITY_FILE` to
serve another file.

```bash
curl 'http://127.0.0.1:8080/rules/centrality?measure=betweenness&limit=10'
```

`measure` is `pagerank`, `betweenness` or `in_degree`; `limit` is 1 to 50. The
response holds `computed_at`, `hydradb_version`, `gds_version`, `method`,
`source_bookmark`, `timings_ms`, `measure` and `rules` (`rank`, `pid`, `document`,
`passage_id`, `pagerank`, `betweenness`, `in_degree`). A missing snapshot, or a measure
that HydraDB refused, returns 404 with the reason.

## Measured runs

Run on 15 Dec 2026 against a scratch HydraDB 0.5.0 node (Bolt agent
`Neo4j/5.26.0 compatible - SlateDBGraph/0.5.0`, `gds.version()` 2.13.0) in Docker
Desktop on an Apple silicon Mac. The source was the local main node.

| Step | First run (empty scratch node) | Committed run (second write) |
|---|---:|---:|
| Read 14,134 citations from the main node (HTTP NDJSON) | 3,498 ms | 3,287 ms |
| Read the most-cited ranking from the main node (Bolt) | 3,091 ms | failed, see below |
| Write 13,015 passage nodes and 14,134 edges | 1,532 ms | 846 ms |
| Count `CITES` edges | 2,371 ms | 3,243 ms |
| `algo.degree`, incoming, every cited passage | 443 ms | 533 ms |
| `gds.graph.project` | 34,292 ms, mostly waiting for the first index generation | 66 ms |
| `gds.pageRank.stream` | refused, see below | 266 ms |
| `gds.betweenness.stream` | 210 ms (512 sampled sources) | 508 ms (all 13,015 sources) |

- Edge count: 14,134 `CITES` edges after the first write, equal to the 14,134 distinct
  `REFERS_TO` pairs read. The second write found 14,134 before and 14,134 after: no new
  edges.
- `algo.degree` check: for the top 100 rules of the most-cited ranking, the in-degree
  from `algo.degree` on `CITES` equalled the Cypher aggregate count for 100 of 100. This
  held for the live ranking in the first run, and in the committed snapshot against the
  ranking cached by `analytics.py` at main node bookmark
  `sgk:1:64656661756c74:64656661756c74:63656c6c2d30:136`.
- The projection held 13,015 nodes and 14,134 relationships.
- Scratch bookmark of the committed snapshot: `...:55`.

What HydraDB refused, with the exact messages:

- `gds.graph.project` before the indexer had published `CITES`:
  `OpenCypher query is not supported yet: no index generation for type CITES yet`.
  The command retries until the projection holds every `CITES` edge.
- `gds.pageRank.stream` with `{maxIterations: 20}`: `OpenCypher query is not supported
  yet: pagerank did not converge in 20 iterations at tolerance 1e-7; raise maxIterations
  or tolerance`. The command now asks for up to 100 iterations, which converged.
- A per-query timeout above 30 seconds: `client_query_runtime_ms rejected by admission
  control: actual 600000 exceeds limit 30000`. The command uses 30 seconds.
- In the committed run the live most-cited read failed because the main node stopped
  responding (`Failed to read from defunct connection`). The snapshot records this
  under `errors.read_source_ranking` (as `Exit: 1`, from an earlier version of the
  command), and the `algo.degree` check was rerun with `--check-only` against the
  cached ranking.

HydraDB PageRank scores sum to 1 over all nodes. Betweenness counts directed shortest
paths through a rule and is not normalised.

## Top 10 of each measure

From `src/niyam/graph/centrality.json`. In-degree is the number of current citing rules.

Keystone rules (PageRank):

| Rank | Rule | PageRank | Betweenness | In-degree |
|---:|---|---:|---:|---:|
| 1 | FSMR Schedule 1 | 0.00512 | 53.0 | 39 |
| 2 | Guidance on Continuous Disclosure 7.2.1 | 0.00449 | 0.0 | 68 |
| 3 | FSMR Part 3.19. | 0.00447 | 5.0 | 9 |
| 4 | FSMR Part 6.Chapter 1.61.(3) | 0.00331 | 27.2 | 15 |
| 5 | FSMR Part 6.Chapter 1.61.(1) | 0.00323 | 23.0 | 14 |
| 6 | Guidance on Continuous Disclosure 7.2.2 | 0.00221 | 48.0 | 54 |
| 7 | FSMR Part 16.199.(1) | 0.00214 | 6.0 | 14 |
| 8 | FSMR Part 16.199.(2) | 0.00211 | 3.8 | 14 |
| 9 | FSMR Part 12.Chapter 3.147.(1) | 0.00187 | 6.0 | 6 |
| 10 | FSMR Part 12.Chapter 3.147.(3) | 0.00179 | 1.0 | 5 |

Bridge rules (betweenness):

| Rank | Rule | PageRank | Betweenness | In-degree |
|---:|---|---:|---:|---:|
| 1 | FSMR Part 22.258.(1) | 0.00014 | 12806.5 | 10 |
| 2 | FSMR Part 13.161.(1) | 0.00009 | 3401.3 | 5 |
| 3 | PRU 1.2.1 | 0.00010 | 910.0 | 1 |
| 4 | Document 33 4) | 0.00007 | 906.9 | 1 |
| 5 | FSMR Part 21.246.(1) | 0.00012 | 823.7 | 6 |
| 6 | AML 3.2.1 | 0.00010 | 777.0 | 1 |
| 7 | Document 33 51) | 0.00006 | 747.5 | 5 |
| 8 | COBS 22.2.3 | 0.00008 | 745.0 | 1 |
| 9 | Document 33 44) | 0.00009 | 697.9 | 5 |
| 10 | FSMR Part 13.169.(5) | 0.00006 | 676.8 | 4 |

FSMR Part 22.258.(1) is the FSMR definitions section ("In these Regulations, unless the
context otherwise requires"). It cites 636 passages (outgoing `algo.degree` on `CITES`)
and is cited by 10, so many citation chains pass through it.

Most cited (in-degree from `algo.degree`):

| Rank | Rule | PageRank | Betweenness | In-degree |
|---:|---|---:|---:|---:|
| 1 | Guidance on Continuous Disclosure 7.2.1 | 0.00449 | 0.0 | 68 |
| 2 | Guidance on Continuous Disclosure 7.2.2 | 0.00221 | 48.0 | 54 |
| 3 | AML 1. | 0.00160 | 0.0 | 40 |
| 4 | FSMR Schedule 1 | 0.00512 | 53.0 | 39 |
| 5 | PRU 4 | 0.00137 | 0.0 | 33 |
| 6 | FSMR Schedule 1.Part 2.Chapter 2.16.(2) | 0.00054 | 0.0 | 29 |
| 7 | FSMR Schedule 1.Part 2.Chapter 2.16.(1) | 0.00054 | 0.0 | 29 |
| 8 | PRU 5 | 0.00090 | 0.0 | 24 |
| 9 | FSMR Part 17.206.(1) | 0.00085 | 0.0 | 24 |
| 10 | MIR 3.8.1 | 0.00052 | 0.0 | 23 |

## Limits

- **Structure only.** HydraDB projections hold no properties, so every citation counts
  the same. The scores say nothing about what a rule requires or how strong a citation
  is.
- **Betweenness sampling.** HydraDB samples 512 source nodes by default (seed 0). The
  command passes every passage as a source, so the committed numbers are exact. A
  smaller `--sampling-size` is faster and approximate.
- **Rebuild after the citation graph changes.** `CITES` is a copy. After a graph
  rebuild, a resolver change or an amendment, rerun the command and commit the new
  snapshot. The snapshot records the source bookmark it was read at.
- **Scratch node only.** The published graph on the main node is not written. GDS on the
  main node would need `CITES` written there and a running `graph-indexer`; neither is
  done.
- **Names.** Documents without a short name in `src/niyam/graph/aliases.py` show as
  "Document N".
