# Adaptive citation walk

`graph_adaptive` and `graph_hybrid_adaptive` are graph retrievers that walk the
citation graph like `graph` and `graph_hybrid`, but add a walked passage to the
top 10 only when it is more likely to be relevant than the search result it
would push out. The aim: keep the gain on citation-dependent questions
(ObliQA-XRef) without the loss on general questions (ObliQA, ObliQA-MP).

The code is in `src/niyam/graph/adaptive.py`. The existing retrievers are
unchanged and their published numbers do not move.

## The problem

`graph` protects the first three search results and then lets walked passages
compete with the other seven. In practice about seven of the top ten are walked
passages. On ObliQA-XRef, where every question needs a citing rule and the rule
it cites, that is what wins (96.4% against 74.1% for BM25 on test). On general
questions over the same corpus the walked passages push out good keyword
matches. On the dev splits a search result at rank 8 to 10 is a gold passage
for about 1% (ObliQA) to 3% (ObliQA-MP) of questions, and the walk replaces
several of them for every question.

## The method in plain words

For one question:

1. Keyword (or hybrid) search returns the seeds. The first 3 always stay.
2. Two batched HydraDB reads, one per direction, return the citation edges of
   the first 20 seeds. Every passage that one of these seeds cites, or that
   cites one of them, is a walk candidate.
3. Each remaining seed in the top 10, and each walk candidate, gets a chance
   of being relevant from a small logistic formula (below).
4. The 7 open places go to the highest chances, seeds and walk candidates
   alike, with at most 5 walk candidates.

If the walk finds nothing likely, the top 10 holds the same passages as the
search results. Places 4 to 10 are then ordered by chance, so a seed linked to
a better seed can move up.

### What the formulas read

All keyword scores are BM25 scores divided by the best BM25 score in the corpus
for the question, so 1.0 means the best keyword match.

For a seed (search result):

| Input | Meaning |
| --- | --- |
| `inv_rank` | 1 / its search rank |
| `keyword` | its keyword score |
| `linked` | 1 / rank of a higher-ranked seed that it cites or is cited by; 0 if none |

For a walk candidate:

| Input | Meaning |
| --- | --- |
| `keyword` | its own keyword score |
| `via_inv_rank` | 1 / search rank of the seed that leads to it |
| `via_keyword` | keyword score of that seed |
| `confidence` | confidence of the citation edge, set by the resolver (1.0 for a unique match, lower for ambiguous ones) |
| `new_words` | share of the question's word weight (IDF) that the candidate contains and the seed does not |

When a candidate is linked to several seeds, the link from the best-ranked seed
counts. A seed's `linked` input only counts links from a seed ranked above it.

Chance = 1 / (1 + exp(-(bias + sum of coefficient times input))). The
coefficients, fitted on dev data, are in `src/niyam/graph/adaptive_weights.json`.
With BM25 seeds they are:

| Scorer | Input | Coefficient |
| --- | --- | ---: |
| seed | `inv_rank` | 3.71 |
| seed | `keyword` | 4.85 |
| seed | `linked` | 2.52 |
| seed | bias | -7.79 |
| walk | `keyword` | 4.78 |
| walk | `via_inv_rank` | 2.22 |
| walk | `via_keyword` | 2.69 |
| walk | `confidence` | 4.53 |
| walk | `new_words` | 2.73 |
| walk | bias | -14.70 |

Every coefficient is positive, so each input can only raise a chance: a better
keyword match, a better-ranked seed behind the link, a surer citation and more
new question words all help. The hybrid-seeded weights are similar and are in
the same file.

### What a user sees

Each walked passage keeps `origin` (`REFERS_TO`) and `path` (the citation in its
original direction), as with `graph`. `Retrieval.meta["walk"]` lists every walk
candidate with its chance, inputs, the seed it came from, the direction and the
citation text, and a reason:

```json
{"pid": "c30b7004-...", "admitted": true,
 "reason": "added: chance 0.182 beats search result #9 (0.036), the best one left out",
 "via_rank": 1, "direction": "cites the seed", "citation": "Rule 7.1.1(1)(b)"}
{"pid": "cbbe3385-...", "admitted": false,
 "reason": "not added: chance 0.045 is below 0.046, the weakest kept (search result #7)",
 "via_rank": 1, "direction": "cites the seed", "citation": "Rule 7.1.1(1)(a)"}
```

`meta["replaced_seeds"]` lists the search results that walked passages pushed
out of the top 10, with their chances.

## How the method and settings were chosen

Only dev data was used: ObliQA-XRef dev (497 questions), ObliQA dev (2,788)
and ObliQA-MP validation (446). No test split was looked at while choosing,
apart from the one allowed baseline check of the existing retrievers (BM25 and
`graph` on ObliQA-XRef test and ObliQA-MP test, which reproduced 74.1% / 96.4%
and 23.3% / 16.6%).

Steps, in order:

1. **Hand rules.** Admit a walked passage when its keyword score is at least a
   share of the keyword score of the seed it would replace, walking only from
   the top R seeds, with a cap. Grid: R in 1, 2, 3, 5, 10; share 0 to 0.9;
   cap 1 to 6. The best rule that did not lose on ObliQA dev or ObliQA-MP dev
   (R = 1, share 0.6, cap 6) reached 85.5% all-gold@10 on ObliQA-XRef dev,
   against 96.4% for `graph`. Hand rules replace the weakest seeds blindly,
   and on ObliQA-XRef the second gold passage is often a seed at rank 6 to 10
   that is linked to the top seed.
2. **One scorer for walk candidates only**, logistic regression over ten
   inputs, admitted above a threshold. Best point without a
   loss on the other two: about 88% to 90% on ObliQA-XRef dev
   (cross-validated). Same weakness.
3. **Two scorers, seeds and walk candidates ranked together** (the method
   above). The `linked` input lets the scorer keep a lower-ranked seed that a
   better seed cites, and replace unlinked low seeds first. This reached
   about 94% on ObliQA-XRef dev with no loss on the other two.
4. **Inputs.** Starting from ten walk inputs and six seed inputs, removing
   inputs one at a time changed dev results by less than 1 point (5 questions
   on ObliQA-XRef dev). The smallest set that kept the result was kept: three
   seed inputs and five walk inputs. Extra inputs tried and dropped: edge
   direction, number of linked seeds, the candidate's keyword score relative
   to the 10th seed, question coverage of the seed and of the candidate, the
   share of question words near the citation in the citing text, words no
   top-10 seed has, and the gap to the next seed's score.
5. **Settings.** Protected seeds 1 or 3 gave identical dev results; 3 was kept
   to match `graph`. A cap of 5 walked passages was as good as 6 or 8 and
   better than 3 or 4. Regularisation 1.0 (0.1 was 0.2 points higher on
   ObliQA-XRef, 10 was 2 points lower). Each dataset has the same total weight
   in training, so the large ObliQA split does not decide alone.

The dev numbers in the next table are five-fold cross-validated: each
question was scored by a model fitted without it. `scripts/train_adaptive.py`
prints this table and writes the weights.

All-gold@10 is the share of questions with every gold passage in the top 10
(Both@10 for ObliQA-XRef). Recall@10 in brackets.

| Retriever | ObliQA-XRef dev (497) | ObliQA dev (2,788) | ObliQA-MP val (446) |
| --- | ---: | ---: | ---: |
| `bm25` | 71.4% (85.1%) | 68.1% (75.5%) | 24.0% (57.4%) |
| `hybrid` | 79.3% (89.3%) | 70.4% (77.5%) | 26.5% (59.1%) |
| `graph` | 96.4% (97.8%) | 62.3% (69.5%) | 17.5% (50.8%) |
| `graph_hybrid` | 96.2% (97.9%) | 65.0% (72.1%) | 19.7% (52.8%) |
| best hand rule, BM25 seeds (step 1) | 85.5% (92.2%) | 68.1% (75.4%) | 24.4% (57.5%) |
| `graph_adaptive`, cross-validated | 93.6% (96.3%) | 68.1% (75.4%) | 24.7% (57.6%) |
| `graph_hybrid_adaptive`, cross-validated | 94.2% (97.1%) | 70.3% (77.4%) | 25.8% (58.7%) |
| `graph_adaptive`, final weights | 93.8% (96.4%) | 68.1% (75.4%) | 24.7% (57.5%) |
| `graph_hybrid_adaptive`, final weights | 94.6% (97.3%) | 70.3% (77.4%) | 25.8% (58.7%) |

The first four rows and the last two come from `niyam eval general --split dev`
through HydraDB (`results/general-*-dev.json`). The last two are in-sample: the
final weights were fitted on these questions, so the cross-validated rows are the
fair dev estimate. The hand-rule row was chosen by grid search on the same dev
data, so it is, if anything, optimistic.

What dev said before any test run:

- `graph_adaptive` kept most of the walk's gain on ObliQA-XRef (93.6% against
  96.4% for `graph`, 71.4% for BM25) and did not lose to BM25 on ObliQA (68.1%
  both) or ObliQA-MP (24.7% against 24.0%).
- `graph_hybrid_adaptive` reached 94.2% on ObliQA-XRef, tied hybrid on ObliQA
  (70.3% against 70.4%, 14 questions won and 16 lost) and was 0.7 points below
  hybrid on ObliQA-MP (25.8% against 26.5%, 4 won, 7 lost). Neither difference
  is significant, but the hybrid-seeded variant did not quite meet the "no worse
  than hybrid" goal on dev. A search result that came from the vector side has a
  low keyword score, so the scorer is quicker to replace it. Fixing that would
  need a vector-similarity input, which was not tried.

The retriever never sees which dataset a question comes from. The only inputs
are the question text, search results, keyword scores and the citation graph.

## Test results

The method and its settings were committed (`a05c31c`) before any test split
was run with the new retrievers. The three test splits were then run once, with
`niyam eval general --split test`, and nothing was changed afterwards. Full
tables with intervals: [BENCHMARK-GENERAL.md](BENCHMARK-GENERAL.md).

All-gold@10 (Recall@10 in brackets):

| Retriever | ObliQA-XRef test (502) | ObliQA test (2,786) | ObliQA-MP test (447) |
| --- | ---: | ---: | ---: |
| `bm25` | 74.1% (86.7%) | 68.4% (75.7%) | 23.3% (56.9%) |
| `hybrid` | 79.7% (89.6%) | 71.1% (78.0%) | 25.3% (57.2%) |
| `graph` | 96.4% (97.9%) | 63.0% (70.2%) | 16.6% (50.6%) |
| `graph_hybrid` | 97.4% (98.6%) | 65.2% (72.0%) | 18.1% (51.2%) |
| `graph_adaptive` | 95.4% (97.6%) | 68.3% (75.5%) | 23.7% (56.8%) |
| `graph_hybrid_adaptive` | 96.2% (98.0%) | 70.5% (77.5%) | 25.7% (57.4%) |

The ObliQA figures cover all 2,786 test questions (every question mapped onto
the corpus). Earlier README figures used the first 700 (BM25 68.0%, graph 62.3%).

Paired against the matching control (questions won / lost, all-gold@10
difference, exact McNemar p):

| Test set | Control | Treatment | Won / lost | Difference | p |
| --- | --- | --- | ---: | ---: | ---: |
| ObliQA-XRef | `bm25` | `graph_adaptive` | 108 / 1 | +21.3 | 3.4e-31 |
| ObliQA-XRef | `graph` | `graph_adaptive` | 7 / 12 | -1.0 | 0.36 |
| ObliQA | `bm25` | `graph_adaptive` | 14 / 16 | -0.1 | 0.86 |
| ObliQA-MP | `bm25` | `graph_adaptive` | 4 / 2 | +0.4 | 0.69 |
| ObliQA-XRef | `hybrid` | `graph_hybrid_adaptive` | 83 / 0 | +16.5 | 2.1e-25 |
| ObliQA-XRef | `graph_hybrid` | `graph_hybrid_adaptive` | 4 / 10 | -1.2 | 0.18 |
| ObliQA | `hybrid` | `graph_hybrid_adaptive` | 10 / 25 | -0.5 | 0.017 |
| ObliQA-MP | `hybrid` | `graph_hybrid_adaptive` | 7 / 5 | +0.4 | 0.77 |

### Reading

- **Kept the citation win.** `graph_adaptive` finds both rules for 95.4% of
  ObliQA-XRef test questions, 1.0 point below `graph` (not significant) and
  21.3 points above BM25. The hybrid-seeded variant is 1.2 points below
  `graph_hybrid`. Both are inside the 2-point target.
- **Removed the loss on general questions for BM25 seeds.** On ObliQA,
  `graph_adaptive` ties BM25 (68.3% against 68.4%, 14 won and 16 lost) where
  `graph` lost 5.3 points. On ObliQA-MP it is 0.4 points above BM25 where
  `graph` lost 6.7. That meets the target of no worse than BM25, within noise.
- **The hybrid-seeded variant still loses a little on ObliQA.** 70.5% against
  71.1% for hybrid, 10 questions won and 25 lost, p = 0.017. Dev pointed the
  same way (a tie on ObliQA dev, -0.7 on ObliQA-MP validation). It is far better
  than `graph_hybrid` (65.2%), but it does not meet "no worse than hybrid". The
  likely cause: search results that came from the vector side have low keyword
  scores, and both scorers read only keyword scores, so these results are
  replaced too readily.
- **The walk now takes about one place** in the top 10 on general questions
  (0.96 on ObliQA, 0.99 on ObliQA-MP) and about 1.8 on ObliQA-XRef, against
  six to seven for `graph`. Ranking quality follows: MAP@10 on ObliQA is 0.611
  against 0.612 for BM25 and 0.600 for `graph`.
- **Nothing was changed after seeing these numbers.**

## Latency

Retrieval latency per question on this machine, p50 / p95 in ms, from the test
runs. The adaptive walk makes the same two HydraDB reads as `graph`. Its extra
work is a BM25 score for every passage (about 0.1 ms), the word weights and
the two small formulas. Measured end to end it adds 0.4 to 1.6 ms at the median.

| Retriever | ObliQA-XRef | ObliQA | ObliQA-MP |
| --- | ---: | ---: | ---: |
| `bm25` | 0.4 / 0.6 | 0.3 / 0.5 | 0.3 / 0.4 |
| `hybrid` | 43.8 / 95.2 | 32.0 / 72.0 | 32.8 / 78.8 |
| `graph` | 26.3 / 42.0 | 22.2 / 41.4 | 22.1 / 44.2 |
| `graph_hybrid` | 63.8 / 95.7 | 50.5 / 83.2 | 52.8 / 104.3 |
| `graph_adaptive` | 26.7 / 41.2 | 22.9 / 41.7 | 23.7 / 49.7 |
| `graph_hybrid_adaptive` | 66.7 / 120.1 | 53.7 / 89.9 | 52.3 / 109.0 |

Building the retriever adds about 0.2 seconds for the word statistics of the
13,015 passages. Timing varies with host load; the machine was shared during
these runs.

## Hybrid walk with cosine similarity

`graph_hybrid_adaptive_vec` adds one input to each scorer. For a seed or a
walked passage, `vector` is its cosine similarity to the question divided by
the highest cosine similarity in the corpus for that question. If the maximum
is zero or negative, the input is zero. A passage outside the 100 dense hits
used for rank fusion still gets its own score.

The retriever embeds the question once with the same BGE prefix and cached
passage matrix as `vector`. It uses the same hybrid rank fusion, two citation
reads, three protected seeds and limit of five walked passages as
`graph_hybrid_adaptive`. The new cosine coefficients are 6.716 for seeds and
3.961 for walked passages. The other coefficients were refitted with them.

The fit used the three dev splits and a read-only export of 14,134 citation
edges. We kept the original settings and regularisation. The code and weights
were committed in `ecaaf34` before the single test run on each dataset.
Five-fold cross-validation on dev gave AllGold@10 / Recall@10 of
95.37% / 97.69% on ObliQA-XRef, 70.34% / 77.39% on ObliQA and
25.56% / 58.60% on ObliQA-MP.

The tables show AllGold@10 / Recall@10. AllGold@10 is Both@10 on ObliQA-XRef.
Hybrid is `hybrid`, Adaptive is `graph_hybrid_adaptive` and Adaptive with cosine
is `graph_hybrid_adaptive_vec`. The dev tables use the final weights on the
questions used to fit them. ObliQA-MP uses its validation split for dev.

Each paired comparison counts questions where only the new walk or only the
control found every gold passage. Changes are the new walk minus the control
in percentage points, with 95% bootstrap intervals in brackets. The p-value
comes from the exact two-sided McNemar test on AllGold@10.

### Dev

| Dataset | Questions | Hybrid | Adaptive | Adaptive with cosine |
| --- | ---: | ---: | ---: | ---: |
| ObliQA-XRef | 497 | 79.28% / 89.34% | 94.57% / 97.28% | 95.57% / 97.79% |
| ObliQA | 2,788 | 70.41% / 77.53% | 70.34% / 77.40% | 70.37% / 77.44% |
| ObliQA-MP | 446 | 26.46% / 59.11% | 25.78% / 58.68% | 25.56% / 58.60% |

| Dataset | Control | Won / lost | AllGold change | p | Recall change |
| --- | --- | ---: | ---: | ---: | ---: |
| ObliQA-XRef | Hybrid | 81 / 0 | +16.30 [+13.27, +19.52] | 8.27e-25 | +8.45 [+6.84, +10.06] |
| ObliQA-XRef | Adaptive | 8 / 3 | +1.01 [-0.20, +2.41] | 0.227 | +0.50 [-0.10, +1.21] |
| ObliQA | Hybrid | 14 / 15 | -0.04 [-0.39, +0.32] | 1 | -0.08 [-0.41, +0.24] |
| ObliQA | Adaptive | 5 / 4 | +0.04 [-0.18, +0.25] | 1 | +0.04 [-0.14, +0.23] |
| ObliQA-MP | Hybrid | 3 / 7 | -0.90 [-2.24, +0.45] | 0.344 | -0.50 [-1.31, +0.22] |
| ObliQA-MP | Adaptive | 2 / 3 | -0.22 [-1.35, +0.67] | 1 | -0.07 [-0.60, +0.37] |

### Test

| Dataset | Questions | Hybrid | Adaptive | Adaptive with cosine |
| --- | ---: | ---: | ---: | ---: |
| ObliQA-XRef | 502 | 79.68% / 89.64% | 96.22% / 98.01% | 96.61% / 98.21% |
| ObliQA | 2,786 | 71.07% / 77.95% | 70.53% / 77.53% | 70.93% / 77.81% |
| ObliQA-MP | 447 | 25.28% / 57.24% | 25.73% / 57.45% | 25.73% / 57.41% |

| Dataset | Control | Won / lost | AllGold change | p | Recall change |
| --- | --- | ---: | ---: | ---: | ---: |
| ObliQA-XRef | Hybrid | 85 / 0 | +16.93 [+13.75, +20.32] | 5.17e-26 | +8.57 [+6.97, +10.26] |
| ObliQA-XRef | Adaptive | 4 / 2 | +0.40 [-0.60, +1.39] | 0.688 | +0.20 [-0.30, +0.70] |
| ObliQA | Hybrid | 9 / 13 | -0.14 [-0.47, +0.18] | 0.523 | -0.14 [-0.40, +0.13] |
| ObliQA | Adaptive | 14 / 3 | +0.39 [+0.11, +0.68] | 0.0127 | +0.28 [+0.04, +0.53] |
| ObliQA-MP | Hybrid | 7 / 5 | +0.45 [-0.89, +2.01] | 0.774 | +0.16 [-0.56, +0.97] |
| ObliQA-MP | Adaptive | 2 / 2 | +0.00 [-0.89, +0.89] | 1 | -0.04 [-0.60, +0.52] |

The new walk found all the gold passages on 11 more ObliQA test questions
than the original hybrid adaptive walk. That reduced the gap to hybrid from
15 questions to four (0.54 to 0.14 points). The interval against hybrid
includes zero and still allows a small loss. It does not establish that the
two retrievers are equivalent.

On ObliQA-XRef the new walk found both passages on two more questions than
the original hybrid adaptive walk. On ObliQA-MP they tied on AllGold@10,
and the new one lost 0.04 points of recall.

All seven existing retrievers reproduced the published ObliQA test results
exactly for AllGold@10, Recall@10, MAP@10, nDCG@10 and mean walked passages.
The comparison includes the groups by gold count and excludes latency.

### Reproduce the cosine run

Use the existing graph and dense index. To refit only the new scorers, run
`PYTHONHASHSEED=0 uv run python scripts/train_adaptive.py --vector`. The
weights are under `seeds.hybrid_vec` in `adaptive_weights.json`. The default
training command still fits only `bm25` and `hybrid`.

```sh
export NIYAM_RESULTS_DIR="$(mktemp -d)"
for split in dev test; do
  for dataset in obliqa-xref obliqa obliqa-mp; do
    names=hybrid,graph_hybrid_adaptive,graph_hybrid_adaptive_vec
    if [ "$dataset" = obliqa ] && [ "$split" = test ]; then
      names=bm25,vector,hybrid,graph,graph_hybrid,graph_adaptive,graph_hybrid_adaptive
      names=$names,graph_hybrid_adaptive_vec
    fi
    uv run niyam eval general --dataset "$dataset" --split "$split" --retrievers "$names" --strict
  done
done
```

## Not done

- One hop only. Two-hop walks were not tried with the gate.
- The scorers are fitted to three RegNLP datasets over one corpus. On another
  regulator's text the coefficients should be refitted on that corpus's dev data.

## Reproduce

```sh
make data data-general graph index
uv run python scripts/train_adaptive.py          # reads HydraDB, dev splits only
make eval-general                                 # three test splits and docs/BENCHMARK-GENERAL.md
```

`scripts/train_adaptive.py --edges edges.jsonl` reads a saved edge list instead
of HydraDB. The committed weights were fitted from a read-only copy of the live
node's 14,134 citation edges; the dev runs through HydraDB gave the same
results as the fitted model on that copy (93.8% and 94.6% all-gold@10 on
ObliQA-XRef dev).
