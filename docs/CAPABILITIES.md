# Capabilities

Every capability of Niyam, the route or command that exposes it, and the HydraDB or SelfGraph feature it is built on.

| For the compliance user | How | Built on |
|---|---|---|
| Ask a question, get an answer with the rules used and the citation path | `POST /ask`, `niyam ask` | graph retrieval in HydraDB |
| See how two rules are connected | `GET /paths`, `niyam graph path` | HydraDB `algo.SPpaths` |
| See how an answer's sources cite each other | `connections` in `/ask` | HydraDB `algo.MSpaths` |
| If this rule changes, what depends on it, to three hops | `GET /passages/{pid}/dependents` | HydraDB `algo.SSpaths` |
| The most-cited rules, and which rulebooks cite which | `GET /rules/most-cited`, `GET /documents/citations` | Cypher aggregates |
| Keystone rules (a change reaches the most of the rulebook) and bridge rules (they join separate parts) | `GET /rules/centrality`, the Insight page | HydraDB `gds.pageRank`, `gds.betweenness` and `algo.degree` on a citation-only edge type |
| The source record behind every citation link | `GET /citations/{from}/{to}` | SelfGraph relation evidence |
| Approve or reject an uncertain link, with a review trail | `POST /citations/{from}/{to}/review` | SelfGraph certification and decisions |
| Every "must" in a passage as a record: actor, action, condition, deadline | `POST /passages/{pid}/obligations` | LLM extraction into SelfGraph entities, quotes verified |
| A rule is amended: history, the text as of a date, what changed | `POST /amendments`, `/history`, `/as-of`, `/changes` | SelfGraph versioned facts, supersede, `diff` |
| The rule as the firm knew it on a past date | `GET /passages/{pid}/replay` | SelfGraph effective time and knowledge time |
| An opt-in exception check: before answering, add the one rule next to the top results that limits them | `check_exceptions` in `/ask` | graph reads beside the top search results |
| A conditions checklist: conditions and exceptions quoted from the answer's rules and the rules one citation away | `GET /conditions` | HydraDB citation reads, SelfGraph obligations |
| Rule context: the parent section and the definitions of the terms a rule uses, for one to ten rules | `GET /rule-context` | HydraDB `PART_OF`, `USES_TERM` and `DEFINES` |
| A check on every answer: unsupported sentences and invented figures | `citation_check` in `/ask` | SelfGraph `check_citations` plus a strict figure check |
| Which graph state produced this answer | `graph_bookmark` in `/ask` | HydraDB bookmarks and consistency modes |
| Every HydraDB read behind an answer, with its time, rows and bookmark | `graph_reads` and `request_id` in `/ask` | Bolt transaction metadata `hydradb.correlation_id` and `hydradb.caller.step` |
| A warning when the question names something the corpus does not contain | `coverage` in `/ask` | the corpus vocabulary, no threshold |
| Which citations the adaptive walk kept or dropped, and why | `walk` in `/ask` | the walk's scorer over HydraDB citation reads |
| A change impact report: dependents, obligations to re-check, changes, as JSON or a Markdown memo | `GET /passages/{pid}/impact-report` | HydraDB `algo.SSpaths`, SelfGraph obligations, reviews and `diff` |
| An audit memo of an answer, with each citation's review status | "Export audit memo" in the web app | `/ask` plus `GET /citations/{from}/{to}` |
| Ask and read in Hindi, Tamil, Bengali and other Indian languages | `language` in `/ask` | Sarvam |
| The regulation graph as a tool for an agent | `make mcp` | SelfGraph MCP server, read-only |
| The same tools over HTTP, with a bearer token | `make mcp-http` | SelfGraph MCP streamable HTTP transport |
| The citation graph as a file | `niyam graph export` | HydraDB HTTP NDJSON streaming |
| Health of the graph and the database | `GET /health`, `niyam trust readiness` | HydraDB `/readyz` and `/metrics`, SelfGraph readiness lint |

Details: [docs/API.md](API.md), [docs/HYDRADB.md](HYDRADB.md), [docs/CENTRALITY.md](CENTRALITY.md), [docs/TRUST.md](TRUST.md), [docs/GRAPH.md](GRAPH.md).
