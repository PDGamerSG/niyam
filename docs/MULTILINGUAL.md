# Questions in Indian languages

`/ask` takes a `language`. A question in another language is translated to
English with Sarvam (`src/niyam/i18n/sarvam.py`), retrieved and answered in
English, and the answer is translated back. This page measures how much
retrieval loses on the translated question, and records what was changed.

## How it was measured

`scripts/measure_translated.py`, on the ObliQA-XRef **dev** split only:

1. 60 dev questions, picked with `random.Random(2026)`.
2. Each translated into Hindi with the project's `LLMClient` (Claude CLI backend,
   `claude-haiku-5-5`, a plain "translate into Hindi" prompt). Cached.
3. Each Hindi question translated back to English by **Sarvam**
   (`sarvam-translate:v1`) through `Translator.to_english(text, "hi")`, the call
   `/ask` makes. 60 Sarvam calls in total, cached to disk; a rerun makes none.
4. Both@10 and Recall@10 on the original English and on the back-translated
   questions, for each retriever. HydraDB is only read.

```bash
export NIYAM_DATA_DIR=... NIYAM_CACHE_DIR=...
uv run python scripts/measure_translated.py translate --env-file path/to/.env
uv run python scripts/measure_translated.py measure
```

Only `SARVAM_API_KEY` is read from the env file. Caches go to
`$NIYAM_DATA_DIR/translated/`, outside the repository.

## Results

Both@10 / Recall@10 on the 60 questions. "Translated" is the Sarvam
back-translation. "Translated, after the fix" is what `/ask` now does with a
translated question (see below).

| Retriever | English | Translated | Translated, after the fix |
|---|---|---|---|
| `graph` (live default) | 0.933 / 0.950 | 0.950 / 0.967 | 0.950 / 0.967 (unchanged) |
| `graph_adaptive` | 0.933 / 0.958 | 0.850 / 0.917 | **0.950 / 0.975** |
| `hybrid` | 0.767 / 0.883 | 0.683 / 0.842 | 0.683 / 0.842 (unchanged) |
| `graph_hybrid` | 0.933 / 0.967 | 0.950 / 0.975 | 0.950 / 0.975 (unchanged) |

What the numbers say:

- `graph` and `graph_hybrid` lost nothing on this set. One question more is
  found on the translation than on the English, which is noise at n = 60.
- `graph_adaptive` lost 5 questions (0 gained). Its seeds are keyword seeds, and
  the adaptive walk keeps the top keyword hits, so lost words hurt it most.
- `hybrid` lost 6 questions and gained 1, on the dense side; BM25 alone did not lose
  (0.633 English, 0.667 translated).

What the translation changes. Of the 60 Hindi questions, 54 kept some English
words, usually the defined term in brackets, so Sarvam often brought the term
back intact. The losses came from the other changes: American spelling (20 of
60 translations use "authorized", "recognized" and similar, while the rulebooks
write "authorised"), and paraphrased terms ("Accepted Spot Commodities" came
back as "approved spot commodities", "Inside Information" as "insider
information", "credible source" as "reliable sources").

## Fixes tried

Each fix applies only to translated questions. Settings were looked at on these
60 dev questions only.

| Fix | `graph` | `graph_adaptive` | `hybrid` | `graph_hybrid` | Kept |
|---|---|---|---|---|---|
| none (translated) | 0.950 | 0.850 | 0.683 | 0.950 | |
| (a) British spelling from the corpus | 0.950 | 0.867 | 0.683 | 0.950 | no |
| (a) spelling + 3 Glossary terms by definition similarity | 0.900 | 0.817 | 0.600 | 0.950 | no |
| (b) hybrid seeds: `graph_adaptive` served by `graph_hybrid_adaptive` | | **0.950** | | | **yes** |

Both@10 in each cell.

(a) Query rewrite (`src/niyam/i18n/terms.py`). `Spelling` swaps a word for the
British form when the corpus uses that form at least five times as often.
`TermRewriter` reads the 884 defined terms of the Glossary table and the quoted
definitions in other passages, embeds "term: definition" with the vector
retriever's model, and appends the terms closest to the question. Spelling
helped one `graph_adaptive` question and nothing else. The term rewrite hurt:
a whole question is close to many definitions at similar scores (cosine 0.55 to
0.75), so the added terms were often wrong. With a threshold high enough to
avoid wrong terms (0.75 and up) it changed one question or none, so it did
nothing. A third version, matching term names to word windows of the question
by word stems, was checked outside the script: it added terms to 14 questions
and lost one question on `graph` and two on `graph_hybrid_adaptive`. Neither
rewrite is used by `/ask`.

(b) Hybrid seeds. Dense seeds match on meaning, so they do not depend on the
exact words. For `graph_adaptive`, hybrid seeds won 6 translated questions and
lost none (paired, on Both@10). On the English questions the same switch would
lose 2 and win none (0.900 against 0.933), which is why it is used for
translated questions only. For `graph` the hybrid version scored the same on
translated questions (0.950 both), so `graph` is not changed.

## What `/ask` does now

`src/niyam/i18n/retrieval.py`, called from the non-English branch of `/ask`:

- A translated question sent with `retriever: "graph_adaptive"` is retrieved
  with `graph_hybrid_adaptive`. `retriever_used` in the response says so.
- Every other retriever, and every English question, is unchanged. English
  questions do not call this module.
- `NIYAM_TRANSLATED_HYBRID_SEEDS=0` turns it off.
- If `graph_hybrid_adaptive` cannot be built (for example the dense model is
  missing), the requested `graph_adaptive` is used and `degraded_reasons` says
  why.

## Limits

- 60 questions is a small set. A difference of one or two questions is noise.
  The 6 to 0 result for hybrid seeds is the only clear one.
- The Hindi was written by a model that kept many English terms in brackets.
  Hindi typed by a person may keep fewer, and then the term loss would be
  larger than measured here. The live question that abstained (with `graph`) is
  an example of that kind, and this set did not reproduce it: `graph` lost
  nothing here.
- Only Hindi was measured.
