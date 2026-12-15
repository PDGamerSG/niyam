# The answer is often in the rule it cites

*Why compliance RAG can miss a rule it names, and how Niyam follows citations in HydraDB*

The answer named the right section of the regulations. That section was missing from the 10
passages the model had read.

We caught this while testing Niyam, the compliance tool we built for HydraDB’s Prove It
hackathon.

A test question asks about a mining company preparing a prospectus in Abu Dhabi Global Market
(ADGM). Prices and volumes in long-term contracts could reveal commercially sensitive details
about its ore reserves. What must the prospectus include, and “what exactly must investors be
able to assess from it?”

Vector search found paragraph 50 of the Guidance on Mining. The answer discussed the assumptions
behind the reserve estimates and the need to give investors enough information to make an
informed decision. It even named section 62(1) of the Financial Services and Markets Regulations
(FSMR).

Niyam followed the citation in the guidance, “section 62(1) of FSMR”. The section came back at
rank 6. It spells out what an investor needs to assess.

- Clause (a) covers “the assets and liabilities, financial position, profits and losses and
  prospects of the Issuer and any guarantor”.
- Clause (b) covers “the nature of the Securities and the rights and liabilities attaching to
  those Securities”.

The benchmark judge marked the graph answer correct for covering both parts. The vector answer
missed both and failed.

Imagine checking the draft prospectus against the vector answer. You could spend the whole
review on how the company estimated its reserves and never ask about the guarantor.

## Why search stopped at the guidance

In retrieval-augmented generation, or RAG, search picks the passages a model will read before it
writes an answer. Our vector search ranks each passage by how closely its meaning matches the
question.

Read those clauses again. They say nothing about mining, ore reserves or sensitive prices. They
set a general test for a prospectus. The mining guidance tells you when to consider that test.

That’s how a rulebook becomes a web of citations. A duty in one place can depend on a
definition, a deadline or an exception elsewhere. Words like “subject to” tell a reader to turn
the page. Vector search can rank that passage highly without following the instruction.

## How we followed the reference

We built the graph from 13,015 passages across 40 ADGM rulebooks. A parser matches references in
the text to passages by rulebook and section number. It never sees the benchmark’s list of
correct passage pairs.

SelfGraph wrote the passages to HydraDB as nodes, with 14,134 `REFERS_TO` links between them. A
single reference can point to several passages. Each link carries evidence. You can see the
exact phrase, its position in the source and the parser’s confidence in the match. The parser
left 975 of 10,793 citation mentions unresolved.

For the plain citation walk, keyword search finds the starting passages. Niyam asks HydraDB what
those passages cite and what cites them. It keeps the strongest search results and lets the
linked passages compete for the remaining places. The reader gets the answer, the quoted sources
and the path between them.

## Did the walk change the answers?

The official ADGM test set for ObliQA-XRef has 502 questions. All depend on cross-references. We
kept the text, the 10-passage limit, the answer model and the prompt fixed. A separate model
graded each answer against a synthetic reference. Lawyers didn’t write those references.

Vector search found both required passages in 72.3% of cases. Keyword search with the plain
citation walk found both in 96.4%.

**Answer accuracy was 69.9% for vector RAG and 88.8% for the plain walk.** The graph got 114
questions right that vector RAG missed. Vector RAG got 19 right that the graph missed.

How much did the walk itself help? We ran the same keyword search with and without it. Adding
the walk turned 98 wrong answers into correct ones and 20 correct answers into wrong ones.

We grouped questions by the rulebook containing the original citation. Across 24 rulebooks, the
graph beat vector search on accuracy in 18, tied in 5 and lost in 1. Against hybrid search,
which combines keywords and vectors, it won in 17 and tied in 7. Some groups were small. Captive
Insurance Business, the only loss against vector search, had just 2 questions.

## When following a citation hurts

A linked passage can crowd out a useful search result. We saw this on ObliQA-MP, a broader test
of questions needing several passages. Keyword search found all required passages in the top 10
for 23.3% of questions. The plain walk managed 16.6%.

So we made the walk selective. It estimates whether a linked passage will help more than the
search result it would displace. With keyword search, this adaptive walk reached 23.7% on the
same test. Those figures measure retrieval only.

We also tried an adaptive walk that starts with hybrid search and scores each passage using
vector similarity alongside other clues. On ObliQA-XRef that version reached **90.0% answer
accuracy**. Its lead over the plain walk was not statistically significant (p = 0.48). We ran
each method once, so we don’t know how much the model and judge vary between runs.

## When should the system say it can’t answer?

On 40 hand-written questions outside the rulebooks, refusal rates were similar. Vector RAG
declined 39 of 40 and the plain walk declined 38 of 40.

On 40 answerable questions, the pattern changed. Vector RAG wrongly refused 5. The plain walk
refused none. This small test counted refusals. It didn’t grade the answers that came back.

## What happens if the rule changes?

If section 62(1) changes, a reviewer needs to find the mining guidance again. This time the
search runs backwards.

HydraDB’s `algo.SSpaths` follows incoming links to find rules that depend on it. `algo.SPpaths`
looks for a shortest path between a pair of rules. `algo.MSpaths` shows connections among the
sources in an answer. These tools help reviewers inspect the graph. The benchmark walk uses
direct citation lookups to select passages.

For a wider review, we copied just the citations to a separate HydraDB instance as `CITES`
edges. That keeps document structure and defined terms out of the counts. `gds.pageRank.stream`
highlights rules cited by other widely cited rules. `gds.betweenness.stream` finds rules that
sit on many of the shortest paths between others.

A correlation ID ties each answer to its database reads. For each successful read, Niyam saves
the consistency mode and a bookmark marking the database’s position at the time. Reads use
causal consistency by default. After a write, Niyam can request strong consistency.

Reviewers can certify individual links in SelfGraph. For approvals and rejections, SelfGraph
records the reviewer, decision and reason. Rejecting a link leaves it in the graph. Versioned
facts distinguish when a change took effect from when the system learned about it. That lets a
reviewer replay the text available at the time. Citation links still reflect the current graph.

## What you can check today

We’ve tested one regulator. On our local directory store, HydraDB 0.5.0 still served reads after
a restart but refused writes. The hosted service rebuilds the graph on startup. Its single CPU
runs the adaptive walk with keyword search and no vector index.

Try the mining question and ask where “and any guarantor” came from. Section 62(1) gives you the
words. Paragraph 50 tells you why they matter in a review of ore reserves.

[Try Niyam](https://niyam.pallabdas.me)

[Read the code and benchmark results](https://github.com/PDGamerSG/niyam)

## Thread

The answer named section 62(1). The model never got to read it. Asked about sensitive ore
reserve details in a prospectus, vector RAG found the mining guidance. It missed what investors
must be able to assess about the issuer and any guarantor.

We built Niyam for HydraDB’s Prove It hackathon. We extracted citations from the text and stored
them in HydraDB through SelfGraph. Niyam followed “section 62(1) of FSMR” from the mining
guidance, showed the path and quoted the missing rule.

On 502 ADGM questions that need cross-references, answer accuracy was 69.9% for vector RAG and
88.8% for the citation walk. Same answer model, same prompt, same limit of 10 passages. A
separate model graded against synthetic references.

Links can crowd out good search results. Our adaptive walk weighs that risk. With vector input
it reached 90.0% accuracy. The lead over the plain walk was not statistically significant.
https://niyam.pallabdas.me https://github.com/PDGamerSG/niyam

<!--
Sources

- web/src/data/compare.json (f8985b31532889ee) | Paragraph 50, section 62(1), rank 6, both answers
  and the quotes from the question, the mining guidance and the regulation.
- README.md | 13,015 passages, 40 rulebooks, 14,134 links, 975 of 10,793 unresolved mentions,
  one regulator and one CPU.
- README.md and docs/BENCHMARK.md | 502 questions, 10 passages, 72.3% and 96.4% retrieval,
  69.9% and 88.8% accuracy, synthetic references and grading.
- results/test-by-rulebook.json (paired) | 114 and 19 against vector, 98 and 20 against keyword.
- results/test-by-rulebook.json and docs/BENCHMARK.md | 24 rulebooks, 18 wins, 5 ties and 1 loss
  against vector, 17 wins and 7 ties against hybrid, 2 CIB questions.
- docs/BENCHMARK-GENERAL.md and docs/ADAPTIVE.md | ObliQA-MP top 10, 23.3%, 16.6% and 23.7%.
- docs/BENCHMARK.md (Adaptive walk) | 90.0% accuracy, p = 0.48 against the plain walk, one run each.
- docs/ABSTENTION.md | 39 of 40 and 38 of 40 refusals, 5 and 0 false refusals on 40 controls.
- docs/HYDRADB.md | HydraDB 0.5.0, paths, correlation IDs, bookmarks, consistency and restarts.
- docs/CENTRALITY.md | Citation-only analysis on a separate instance.
- docs/TRUST.md and docs/ROADMAP.md | Evidence, certification, decisions and versioned facts.
- docs/GRAPH.md | Resolving a reference to several passages.
- docs/PLAN.md, docs/RESULTS.md and src/niyam/graph/aliases.py | Hackathon and full names.
-->
