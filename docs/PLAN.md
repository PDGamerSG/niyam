# Plan

## 1. The hackathon

*Prove It*, the HydraDB hackathon (13 to 15 December 2026, 48 hours). One rule: build on HydraDB as the graph database, with SelfGraph turning text into the graph. The bar: pick a public benchmark with real documents, gold answers and an official test split; beat vector RAG on the same text with the same LLM; report accuracy, cost and latency per question; `make eval` reruns every number. Judging is half engineering (a real gain over a fair baseline, a graph doing work a vector index could not, rerunnable numbers) and half go-to-market (who needs it, would they pay).

## 2. What we looked at

### Entries already in this hackathon

Eighteen public repositories were visible on 14 December. They cluster:

| Area | Entries | Benchmarks used |
|---|---|---|
| Finance filings | selfgraph-finance, filinggraph, crosshold, quarterline | FinanceBench, SEC 10-K sets |
| Contracts | creditgraph, argus, clausegraph | KG-MuLQA-D, LegalBench-RAG |
| Statute versions | in-force, stare | UK Acts |
| Clinical trials and evidence | TrialTrace, trial-graph, corroborate | MedEvidence, clinical-trials-qa |
| News and multi-hop | hydradb-graphrag, elenchos, wirepath | MultiHop-RAG |
| Dated facts | Vigencia, graise, staleguard, hopgraph | TimeQA, own sets |

Nobody had taken **regulatory compliance**, and nobody was using **ObliQA-XRef**.

### What past winners of graph hackathons have in common

From the published results of the Neo4j Aura Agent hackathon (winner: ConspiracyGraph Agent), FalkorDB's conference knowledge-graph hackathon (winner: Rally), and the two TigerGraph GraphRAG hackathons of 2026:

1. **The graph is the reasoning, not the storage.** Winners ran traversals or graph algorithms that produce the answer. Projects that stored chunks in a graph and then did vector search did not place.
2. **The answer shows its path.** Judges at Neo4j scored "shows its reasoning" as its own criterion. TigerGraph scored evidence quality separately from accuracy.
3. **Accuracy against a held-out truth set.** TigerGraph weighted it at 30%, measured on data the teams had not seen.
4. **One user, one painful question.** Each winner could be described as "X for Y" in one line.
5. **A fair baseline and a matched control.** The strongest write-ups compare against a baseline that gets the same token budget, and separate the gain that comes from the graph from the gain that comes from better search.

Niyam is built around these five points.

## 3. The idea

**Niyam is a compliance copilot that follows the cross-references.**

Regulations are citation graphs written as prose. A rule says "subject to Rule 19.17.1" and the deadline lives in 19.17.1. A question that needs both rules is exactly where vector search fails: the cited rule often shares almost no words with the question, so it is not similar to it. A graph edge does not need similarity.

**Why this benchmark.** ObliQA-XRef was built to measure this failure. Each of its questions passed a judge that checked the source passage alone is insufficient and the cited passage adds essential information. It has an official test split (502 questions on ADGM), gold evidence pairs, reference answers, and published baselines from its authors for BM25, dense retrieval and hybrid search. So our numbers can be checked against theirs.

**Why the graph does work a vector index could not.** The decisive step is a hop along a `REFERS_TO` edge that was extracted from the text of the citing rule. No embedding is involved in that hop.

## 4. Who needs it and would they pay

**Buyer.** Head of Compliance or the Chief Risk Officer at a regulated financial firm: banks, non-bank lenders, payment companies, brokers, asset managers, insurers. **User.** Compliance analysts, regulatory lawyers, product managers who must check a feature against the rulebook.

**The pain.**

- Rulebooks change constantly, across several regulators at once, and every change has to be read against the rules that cite it.
- A wrong reading of a rule is a finding, a fine, or a product launch rolled back.
- Analysts do the cross-reference walk by hand today: open the rule, open the three rules it cites, open the definitions.

**Why they would pay.** The spend already exists: compliance teams buy regulatory research and change-management tools today, and RBI has asked banks and larger NBFCs for workflow-based compliance tools (RBI/2023-24/117). Several vendors, including two in India, already give answers with citations. What none of the vendor pages we opened claims is the citation path from one rule to another, what a rule said on a given date, and which rules depend on a changed rule. Those are this product. RBI's guidance on AI asks for "transparency, explainability and traceability", which is the same requirement from the regulator's side. Sources, competitors and the claims we could not verify are in [MARKET.md](MARKET.md).

**India first.** India has thousands of registered non-bank lenders and fintechs, and a very active regulator. The Reserve Bank of India replaces older circulars with Master Directions that say which earlier circulars they supersede. Compliance teams at smaller lenders work in Hindi and regional languages. Niyam takes a question in an Indian language (Sarvam), answers it from the graph, and returns the answer in the same language with the English source quoted.

**Pricing.** Per seat for the copilot, plus a per-rulebook fee for change monitoring. A design-partner pilot is one rulebook and one team. Price points and market-size figures are to be validated with design partners; none are claimed here.

**Wedge and expansion.**

1. Question answering over one regulator's rulebook, with paths (this repository).
2. Change monitoring: when a rule changes, list every rule, policy and control that cites it (a reverse walk on the same graph).
3. Obligation register: every "must" in the rulebook as a record with actor, action and condition, mapped to the firm's own controls.
4. Policy gap analysis: the firm's internal policies ingested into the same graph and linked to the obligations they satisfy.

## 5. What is in the product

| Capability | What it does | Graph feature |
|---|---|---|
| Text to graph | Passages, hierarchy, citations, defined terms | SelfGraph schema and insert on HydraDB |
| Citation resolver | "Rule 3.2.1", "Section 102(2) of FSMR" to the passage they name | Deterministic rules. 91% of mentions resolve; an LLM step for the rest is not built |
| Graph retrieval | Seed by search, walk `REFERS_TO` in both directions | Cypher traversal in HydraDB. Definitions are stored but not walked |
| Answers with path | Answer, the rules used, the edge between them, the quoted citing phrase | Path returned with every answer |
| As-of and what changed | A superseded rule keeps its history; ask as of a date; diff two dates | SelfGraph versioned facts, supersede, diff |
| Impact analysis | "What cites this rule?" | Reverse traversal |
| Indian languages | Ask and read in Hindi, Tamil, Bengali and others | Sarvam translate |
| Benchmark | Accuracy, cost, latency per question against vector RAG | `make eval` |
| HTTP API | `/ask`, `/passages/{id}`, `/impact/{id}`, `/changes` | FastAPI |

## 6. Partners and integrations

- **HydraDB**: graph storage and traversal (Bolt and HTTP).
- **SelfGraph**: text to graph, schema, versioned facts. Its MCP server lets an agent read the same graph.
- **Anthropic Claude**: answer model and judge.
- **Sarvam**: Indian-language translation of questions and answers.
- HydraDB's website lists a vector store and connectors (workspace, email, CRM) as plugins of its hosted platform. They are not part of the open-source build used here.

## 7. Evaluation protocol

- Corpus: the 13,015 ADGM passages, identical for every pipeline.
- Split: settings are chosen on **dev** (497 questions). **Test** (502 questions) is run for the report.
- Pipelines: vector RAG (dense embeddings, top 10), BM25, hybrid (reciprocal rank fusion of both), graph (keyword seeds plus citation walk, no vectors), graph with hybrid seeds.
- Matched control: hybrid versus graph with hybrid seeds differ only in the graph walk.
- Same answer model, same prompt, same passage budget (10) for every pipeline.
- Retrieval metrics from the benchmark: Recall@10, Both@10 (source and target both retrieved), SRC-only, TGT-only, Neither, PairMRR.
- Answer accuracy: an LLM judge compares each answer with the reference answer. The judge prompt and every judgement are saved.
- Cost and latency per question, measured end to end.
- The benchmark's reference answers are synthetic, not written by lawyers. Its judge marks each test answer as supported by the two passages; its optional answer-validation stage is not marked as passed for the test rows. We say so wherever a number is shown.

## 8. Limits

- One regulator in the benchmark. The UK PRA Rulebook half of ObliQA-XRef is the next corpus.
- Citation resolution across documents ("Section 58 of FSMR") is harder than inside a document and is where the resolver loses recall.
- Not legal advice. The product shows sources so a qualified person can check them.
