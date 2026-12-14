# Regulation graph

Run from the repository root with Python 3.12 and the project dependencies installed.
Set `NIYAM_DATA_DIR` to the directory containing `adgm/`, or run `make data`.

```bash
make hydradb
uv run niyam graph build
uv run niyam graph stats
uv run niyam graph resolve-report --split dev --sample 20
uv run niyam graph compare --split dev
uv run niyam graph refs 05a7c46a-5ae7-46dc-9959-0022589fb3c0
uv run niyam graph impact af65ff3c-f0e5-4696-bfa9-e84675e773cb
```

The last two commands follow the same GEN citation in opposite directions.
The compare command measures retrieval with a budget of ten passages. It makes
no model calls. Change the split to `test` only for the final evaluation.

## Storage

Compose runs HydraDB 0.5.0 on localhost. The default Bolt port is 7687 and
the development token is in `.hydradb/auth-token`. To use another port, set
both `NIYAM_HYDRADB_BOLT_PORT` and `NIYAM_HYDRADB_URI`. To keep two stores
separate, set `NIYAM_HYDRADB_STORE` to a different directory. Never run two
servers against the same directory. Compose sets a 128 MiB SlateDB cache
and a 1.5 GiB container memory limit. The first load on a shared Docker
Desktop host ran out of memory. The complete load took 188.55 seconds on
an isolated Colima instance with two CPUs and 4 GiB of RAM. Docker Desktop
served the dev queries from a copy but stalled during a later count check.
The build verification and statistics now read properties and edges in
batches of 256 entities. A repeat build verified all stored facts in 16.52 seconds without writes.
The final evaluation used the isolated instance.
To use that instance from the original graph worktree, run the following
before `make hydradb`. A fresh checkout can use the defaults.

```bash
export DOCKER_CONTEXT=colima-niyam-graph
export NIYAM_HYDRADB_STORE=./.hydradb/isolated
```

The writer sends batches of at most 1,500 entities, then relations, through
SelfGraph 0.3.0 `insert.facts` and `HydraDBStore`. It uses a strict schema,
explicit IDs, exact entity resolution and namespace `niyam-regulations`.
No custom Cypher writes are used. Run `graph build` again to compare the
stored properties and finish missing batches. Use `graph build --rebuild`
to replace this namespace's entities and their incident relations, including
when the corpus shrinks or the resolver removes edges. For a small trial
use `--limit 500` on an empty store. The build saves counts to
`results/graph_stats.json`. The stats command counts current facts in HydraDB
and includes the saved mention totals when the counts match.

Each Document has its integer document ID. Each Passage stores the benchmark
PID, document ID, original passage ID and full text from the shared loader.
A passage belongs to the nearest unambiguous ancestor in its dotted path,
or to its document. A Term represents an exact capitalised phrase of two or
more words defined with "means". DEFINES links the defining passage to it.
USES_TERM links other passages with that phrase. This small vocabulary does
not distinguish definitions of the same phrase in different rulebooks.

## Resolving references

Only the passage corpus enters extraction. The alias table in
`src/niyam/graph/aliases.py` records the clues for each identified document.
A named document takes precedence. Unqualified references stay local, with
an FSMR fallback for unmatched integer sections and numbered paragraph clauses.
Part and chapter prefixes are stripped from rule addresses, while schedules
keep their own numbering. For example, section 102(2) matches
`Part 9.102.(2)`. Guidance stays distinct from the rule it describes.
All PIDs sharing one address are retained.

Lists and short ranges expand to individual numbers. A reference to an entire
split section can reach its heading and clauses. A lettered clause can use its
containing rule. A book name alone points to its opening passage. Each
REFERS_TO edge keeps the raw citation, nearby source text, resolver `rule`
and a heuristic confidence. A unique match scores 1.0, a containing rule
at most 0.9, multiple matches at most 0.85, inferred FSMR at most 0.8,
the opening of a rule section 0.7 and a whole book 0.5. The strongest
mention wins for repeated directed pairs. Resolved mentions include self
references, which do not become edges. No language model is required.
Unlabelled numbers, missing documents and ambiguous local references can
still produce missed or incorrect links.

## Retrieval

The Bolt reader uses SelfGraph's numeric keys to seek the seed PIDs in one
query per direction. It reads only current RELATES records in the regulation
namespace and checks the logical relation type. The stored evidence and
confidence are inside the JSON properties of the relation. This depends on
SelfGraph's HydraDB encoding. Run `uv run pytest -m live tests/graph` on a
loaded database after upgrading the SDK. The native path procedure filters
physical relation types, so it cannot isolate REFERS_TO from other RELATES
edges. The retriever uses explicit citation walks.

For each question the graph takes the top 20 seeds and protects the first
three. It divides each seed's score by the best score and by rank to the
power 0.2. An unprotected seed competes at 0.4 times this weight. A neighbor
competes at the seed weight times confidence times `0.5 + 0.5 * relevance`.
Relevance is the neighbor's BM25 score divided by the best BM25 score, or
zero outside the first 300 keyword hits. Reverse walks get another factor
of 0.95. The strongest path wins. Paths preserve the original citation
direction even on reverse walks. The default is one hop. Passing `hops=2`
adds another pair of batch queries with a 0.7 discount. The hybrid factory
uses the same walk with hybrid seeds.

## Dev evaluation

Settings were selected on the 497 dev questions. The search varied seed
depth (5, 10, 20), protected seeds (1, 3, 5), reverse weight (0.75, 0.95),
keyword weight (0.5, 0.85, 1), rank exponent (0, 0.2, 0.5) and unprotected
seed weight (0.1, 0.4). The objective was Both@10. A seed weight of 0.4
tied 0.1 and keeps more weight on direct matches.

| Retriever | Both@10 | Recall@10 |
| --- | ---: | ---: |
| BM25 | 355/497 (71.43%) | 846/994 (85.11%) |
| Graph | 479/497 (96.38%) | 972/994 (97.79%) |

Both@10 counts questions with both gold PIDs. Recall@10 counts retrieved gold
PIDs across questions. These figures measure retrieval only. Mean dev latency
on Colima was 0.61 ms for BM25 and 28.54 ms for graph. Both used zero paid API calls.
Latency excludes building the index and opening the driver.

## ADGM graph counts

| Type | Count |
| --- | ---: |
| Document | 40 |
| Passage | 13,015 |
| Term | 62 |
| PART_OF | 13,015 |
| REFERS_TO | 14,134 |
| DEFINES | 63 |
| USES_TERM | 1,179 |

The parser resolved 9,818 of 10,793 mentions (90.97%). A mention can
resolve to multiple passages. Lists and ranges count each number separately.

The stored citation direction matched 495 of 497 dev questions (99.60%),
or 355 of 356 distinct pairs (99.72%). The 302 distinct source passages
had 759 outgoing edges. The 355 labelled matches give a precision lower
bound of 46.77% because the benchmark does not enumerate every valid citation.
In a separate spot check of the 20 edges printed by the command above,
all 20 targets were at or within the cited address. The sample uses seed 42
and only includes dev sources. The check covers numbering alone.
