# Roadmap

This is the technical plan for taking Niyam from a benchmarked prototype to a product. It comes from a review of the code, the data and the upstream projects. Each item says what was measured and what is still an estimate.

## What is solid today

- Citation retrieval on the official ObliQA-XRef test split: both required rules in the top 10 for 96.4% of questions, against 72.3% for vector RAG and 79.7% for hybrid search. Reproducible with `make eval`.
- The graph is built from corpus text only: 14,134 citation edges, 91% of citation mentions resolved.
- 190+ offline tests, and live tests against HydraDB.

## What is not solid yet

These are known and measured. They set the order of the roadmap.

| Gap | Evidence |
|---|---|
| The plain citation walk hurts on questions that do not depend on a citation | ObliQA-MP: BM25 23.3%, graph 16.6% (all gold passages in the top 10). ObliQA: 68.4% against 63.0%. The adaptive walk removes this loss with keyword seeds (68.3% and 23.7%, with 95.4% on ObliQA-XRef); with hybrid seeds it is still 0.5 points below hybrid on ObliQA |
| One regulator, one corpus | Only ADGM is ingested |
| 9% of citation mentions are unresolved | 975 of 10,793. Largest classes: guidance references that belong to another rulebook (281), schedule-qualified paragraphs (151), references to whole parts, chapters and schedules that have no node (137), references to documents outside the corpus (81) |
| `/ask` answers from the current corpus | Dated text is read through the history routes, not used in retrieval |
| Citations are not versioned | An amendment changes a rule's text but its citation edges are not recomputed |
| No user accounts | One shared key protects write routes; reviewer names are free text |
| Rebuild is destructive | `niyam graph build --rebuild` deletes reviews and obligations stored in the same namespace |
| Tenant isolation is not verified | A second HydraDB database scope was rejected by the node in testing |
| Only three live checks of obligation extraction | No accuracy measurement of extracted obligations |

## Next two weeks

| # | Work | Why | Effort |
|---|---|---|---|
| 1 | Done for keyword seeds: the adaptive walk (`graph_adaptive`), now also through the answer and judge run (87.1% against 88.8% for the plain walk on ObliQA-XRef, not significant). Left to do: give the hybrid-seeded variant a vector-similarity input | The hybrid-seeded variant is 0.5 points below hybrid on ObliQA | 2 to 3 days |
| 2 | Done: ObliQA and ObliQA-MP run in `make eval` (`make eval-general`), retrieval only, all test questions mapped onto the corpus | Guards against tuning for one benchmark | |
| 3 | User accounts and roles on write routes; separate caches per tenant | Needed before any private document enters the system | 4 to 6 days |
| 4 | UK PRA Rulebook, the second corpus of ObliQA-XRef | 38,916 passages, 334 documents, 1,244 test questions. Its passages carry hyperlinks: all 862 distinct dev gold pairs are recoverable from links after normalising dated paths, against 57 from text patterns. Needs a link-based resolver, string document ids and per-corpus builds | 5 to 8 days |

The PRA Rulebook's terms require a licence for commercial use of its content. The benchmark run is research use; a product on that content needs the licence first.

## Next two months

| # | Work | Why | Effort |
|---|---|---|---|
| 5 | Version citations and obligations with the text | A dated answer needs the citations that were in force on that date | 10 to 15 days |
| 6 | Change monitoring for one Indian regulator | RBI publishes HTML and PDF with circular numbers and a notification feed, and allows accurate reproduction with acknowledgement. Start with one Master Direction and its amending circulars: detect, ingest, supersede, walk to affected rules and obligations, notify | 12 to 18 days |
| 7 | Resolver improvements and a reviewed sample of edges | Fix the four largest classes of unresolved mentions; measure edge precision on a sample a lawyer has checked | 7 to 12 days |
| 8 | Tenant isolation and audit storage | One HydraDB scope per customer, verified with two populated tenants; append-only audit records | 10 to 15 days |

## Next six months

| # | Work | Why | Effort |
|---|---|---|---|
| 9 | Policy and control mapping | Link a firm's policy clauses and controls to obligations, and report missing coverage, partial coverage and untested controls. A reviewer approves each mapping | 25 to 40 days |
| 10 | Persistent search and incremental ingestion | The keyword index and the vector matrix are in memory and the build is a full pass. Fine at 13,000 passages; not at a million | 20 to 30 days |
| 11 | More regulators, with permission where the terms require it | See the sources table below | 20 to 35 days |

Effort figures are estimates in engineering days.

## Sources for more regulators

Checked against each source's own pages. Difficulty is a judgement.

| Source | Format and cross-references | Reuse terms as stated by the source | Difficulty |
|---|---|---|---|
| UK legislation.gov.uk | XML with explicit citation and internal-link elements, API and feeds | Open Government Licence v3, some dual licensing | Low to medium |
| US eCFR | Bulk XML by title; section ids, some reference elements, many plain-text references | US federal works are generally public domain, with exceptions | Medium |
| US Federal Register | JSON API with CFR references, bulk XML | Same | Medium to high |
| EUR-Lex | Formex XML with document references and ELI identifiers, SPARQL, bulk downloads | Commercial reuse generally permitted; consolidated texts CC BY 4.0 | Medium to high |
| FCA Handbook | Registered, rate-limited API, HTML with numbered references | Open Government Licence v3 plus site terms | Medium |
| RBI | HTML and PDF, circular numbers, hyperlinks, notification feed | Accurate, unmodified reproduction with acknowledgement | High |
| SEBI | HTML listings and PDF, supersession clauses, feed | Prior permission required for reproduction | High |
| IRDAI | PDF in two languages | Accurate, attributed reproduction permitted | High |
| IFSCA | HTML listings and PDF | Not established | High |
| UK PRA Rulebook | HTML with hyperlinks between rules | Licence required for commercial use | Low, once licensed |

## Scale

Measured at 13,015 passages: graph build 189 seconds through SelfGraph on HydraDB; keyword index about 80 MB of process memory; vector matrix 40 MB; a cold "most cited" aggregate 3.5 seconds.

Projected by straight scaling, which is an assumption and not a measurement:

| Passages | Vector matrix | Build | Cold aggregate scan |
|---|---:|---:|---:|
| 100,000 | 0.3 GB | 24 minutes | 27 seconds |
| 1,000,000 | 3 GB | 4 hours | 4.5 minutes |
| 10,000,000 | 31 GB | 40 hours | 45 minutes |

What to change at each step: at 100,000, keep counters up to date on write and stop scanning; at 1,000,000, a persistent inverted index, approximate vector search and streaming ingestion; at 10,000,000, one graph per regulator and per tenant with distributed retrieval. HydraDB's design supports the storage side of this (object storage, separate indexer, independent cells, one writer per scope). None of it has been load-tested with this application.

## Three risks

1. **A wrong compliance conclusion.** Reduce it by measuring retrieval by question type, checking every answer against its sources, and keeping a person in the loop for anything material. The product shows sources so that a qualified person can check them; it does not replace that person.
2. **A stale answer.** Reduce it by versioning citations, obligations and search indexes together with the text, and by testing backdated amendments and replay.
3. **Exposure of a customer's documents.** Reduce it by separate stores, credentials, caches and access rules per tenant, tested before any private document is ingested.

## Upstream issues found

Reproduced on SelfGraph 0.3.0 and HydraDB 0.5.0. Candidates for reports or patches upstream.

| Project | Issue |
|---|---|
| SelfGraph | `check_citations("The fee is 1.25% [1].", [{"n": 1, "text": "The fee is 25.1%."}]).ok` is `True`: the tokenizer splits decimals. Already reported upstream as [selfgraph#1496](https://github.com/hydra-db/selfgraph/issues/1496) |
| SelfGraph | Two evidence items with the same number are accepted, and the verdict depends on their order. Reported as [selfgraph#1609](https://github.com/hydra-db/selfgraph/issues/1609); fixed upstream by [selfgraph#1649](https://github.com/hydra-db/selfgraph/pull/1649) (merged) |
| SelfGraph | `check_citations` reports a sentence opener such as "Under" or "However" as unsupported. Reported as [selfgraph#1608](https://github.com/hydra-db/selfgraph/issues/1608); fix proposed in [selfgraph#1648](https://github.com/hydra-db/selfgraph/pull/1648) |
| HydraDB | A relationship property map on a variable-length pattern returns no rows, without an error. Reported as [hydradb#449](https://github.com/hydra-db/hydradb/issues/449) |
| HydraDB | `EXPLAIN` over Bolt runs the query and returns its rows. Already reported upstream as [hydradb#348](https://github.com/hydra-db/hydradb/issues/348) |

## What HydraDB 0.5.0 does not have

Checked on the local node with read-only probes or in the HydraDB source, 15 Dec 2026, so that nothing here is claimed for it.

| Feature | Status | Evidence |
|---|---|---|
| Vector index (`db.index.vector.*`) | Not available | probe: "cannot authorize an unsupported Cypher clause". Niyam's vector search runs in the API process |
| Full-text index (`db.index.fulltext.*`) | Not available | probe: same error. Niyam's keyword search runs in the API process |
| `SHOW INDEXES`, `db.labels()`, `dbms.procedures()` | Not available | probe: parse errors or unsupported clause |
| `CONTAINS`, `ENDS WITH` in `WHERE` | Not available | probe; `STARTS WITH` works |
| `min`, `max`, arithmetic in `RETURN` | Not available | probe: "RETURN currently supports <binding>.<property> or count(*)" |
| Community detection, similarity, personalised PageRank | Not available | source: only PageRank and betweenness; `sourceNodes` refused |
| Reading at an old sequence (time travel) | Not available | source: `read_epoch` is refused; bookmarks give causal reads only |
| Change feed | Not found | no route or procedure in the source |
| Explicit transactions | Not available | probe: "explicit transactions are not supported; use auto-commit RUN queries" |
| Writes to a local-directory store after a restart | Not available | hosted service logs: `PutMode::Update not yet implemented by LocalFileSystem`. Reads work; the hosted service rebuilds the store on each start |

Dated reads in Niyam ("the rule as of a date", "as the firm knew it") come from SelfGraph's effective time and knowledge time, not from HydraDB.

SelfGraph 0.3.0's `check_answerable` did not finish within 120 seconds for one question on the HydraDB namespace (it reads every entity and relation), so `/ask` uses a deterministic corpus coverage note instead. SelfGraph `search` took 11.7 seconds on the same namespace.
