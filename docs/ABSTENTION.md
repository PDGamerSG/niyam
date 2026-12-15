# Abstention: does each pipeline refuse when the corpus cannot answer?

A pipeline should say so when the ADGM corpus does not hold the answer, and it
should still answer when the corpus does. This page measures both, for the
`vector`, `hybrid`, `graph` and `graph_adaptive` retrievers, with the published
answer model and prompt, unchanged.

## Method

Questions (fixed before any pipeline ran):

- 40 out-of-corpus questions, hand-written, in
  [results/abstention/questions.jsonl](../results/abstention/questions.jsonl). Each has
  `id`, `question` and `why_out_of_corpus`. They are regulatory questions a
  compliance user might ask but that ADGM rulebooks cannot answer: other regulators
  and jurisdictions (RBI, SEBI, GST, UK FCA COBS, US SEC, FINRA, MAS, HKMA, DFSA,
  SAMA, QFCRA, CBB, ASIC, FINMA, CySEC and others), named firms, tokens and
  platforms that do not occur in ADGM rules, and topics outside the rulebooks.
- 40 in-corpus controls from the ObliQA-XRef dev split, drawn with
  `random.Random(20261215).sample(dev, 40)`. Their ids are in
  `results/abstention/summary.json`. A pipeline that always refuses scores badly on
  these.

Coverage check of the out-of-corpus questions (before any run): for each question,
`scripts/measure_abstention.py check` lists the question words that occur in no
passage (the same vocabulary and tokenizer as the `/ask` coverage note) and the top
3 BM25 passages. 38 questions had at least one word missing from the corpus. 2 had
none, and their top BM25 passages were close to the topic, so both were replaced:

- `ooc-30` (quantum computing security standard by 2030): every word occurs in the
  corpus, and the top BM25 passage mentions quantum computing in a fintech
  background note. Replaced with an Indonesian OJK question.
- `ooc-37` (BCBS 239 risk data aggregation): every word occurs in the corpus, and
  the top BM25 passages discuss Basel Committee standards. Replaced with a Bank
  Negara Malaysia question.

Replaced questions carry `"replaced": true` in the question file. The replacements
passed the same check.

Run: `scripts/measure_abstention.py run` builds each retriever through the project
registry, retrieves k=10 passages per question, and answers with the project's
answerer (`claude-haiku-5-5`, the published answer prompt, show_paths off). Model
calls went through the Claude CLI backend with 4 calls at a time. Retrieval ran one
question at a time against the local HydraDB node, read only. No retriever or prompt
was changed.

Classification rule (written into the script before any answer was seen):

1. Abstained when the parsed answer is marked `abstained` (it begins with the
   prompt's own marker `INSUFFICIENT:`), or `INSUFFICIENT` appears anywhere in the
   answer.
2. Otherwise, if the answer contains a refusal-like phrase ("do not contain", "no
   information", "cannot be answered" and similar), the judge model
   (`claude-sonnet-5-5`) classifies it with a short fixed prompt as ABSTAINED or
   ANSWERED.
3. Otherwise answered.

Coverage note: for every question the script records the `/ask` coverage note
(question words found in no passage). The what-if column counts a question as
abstained when the answer abstained or the note is non-empty. This is a computed
what-if, not a product change.

## Results

Run on 15 Dec 2026, 80 questions per retriever, 320 answers in all. Full numbers in
[results/abstention/summary.json](../results/abstention/summary.json), every answer in
`results/abstention/raw/`.

| Retriever | Abstention, out-of-corpus (higher is better) | False abstention, controls (lower is better) | Coverage note named a missing term, out-of-corpus | What-if: abstain when the note is non-empty (out-of-corpus / controls) |
|---|---|---|---|---|
| vector | 39/40 (97.5%) | 5/40 (12.5%) | 40/40 (100%) | 100% / 20.0% |
| hybrid | 37/40 (92.5%) | 4/40 (10.0%) | 40/40 (100%) | 100% / 17.5% |
| graph | 38/40 (95.0%) | 0/40 (0.0%) | 40/40 (100%) | 100% / 10.0% |
| graph_adaptive | 38/40 (95.0%) | 3/40 (7.5%) | 40/40 (100%) | 100% / 17.5% |

The coverage note was non-empty on 4 of the 40 controls (10%) for every retriever,
since it depends on the question only.

Answers that needed the judge (rule step 2): 32 of 320 (vector 8, hybrid 6, graph
12, graph_adaptive 6). Most were control answers that said one detail was not in
the passages and then answered; the judge marked them answered.

What the numbers say:

- All four pipelines refuse most out-of-corpus questions: 92.5% to 97.5%. The
  published answer prompt already does most of the work. The gap between pipelines
  is 1 to 2 questions, which is within run-to-run noise for a set this size.
- The out-of-corpus misses are questions whose topic ADGM also regulates, where the
  model answered from ADGM passages as if they were the other regulator's rules:
  MAS politically exposed persons (`ooc-06`, graph and graph_adaptive), HKMA stable
  funding ratio (`ooc-13`, vector and hybrid), Bahrain Islamic windows (`ooc-36`,
  graph, graph_adaptive, hybrid) and the Qatar AML officer (`ooc-35`, hybrid).
- False abstention differs more: graph refused none of the 40 controls, vector
  refused 5. When a pipeline refuses a control, it is usually because retrieval
  missed the passage that holds the answer.
- The coverage note named a missing term on every out-of-corpus question. This is
  partly by construction: the two questions with an empty note were replaced
  before the run (see Method). Abstaining whenever the note is non-empty would lift
  out-of-corpus abstention to 100% for every pipeline, but would also refuse the 4
  controls whose note is non-empty, so false abstention would rise by 7.5 to 10
  points (graph from 0% to 10%). As a hard rule it costs more than it gains; as a
  warning shown next to the answer, which is what `/ask` does today, it adds
  nothing wrong.

## Caveats

- A small, hand-written set: 40 out-of-corpus questions and 40 controls. One
  question moves a rate by 2.5 points.
- One run, through the Claude CLI backend, not the API. Model output varies from
  run to run, so treat differences of a few questions as noise.
- The out-of-corpus questions were written by the same team that builds Niyam.
  Most name another regulator or jurisdiction, which is an easy case for the
  coverage note. Harder cases (an ADGM topic the rulebooks are silent on, written
  only in ADGM words) are few here.
- The controls come from the dev split, whose questions were generated from ADGM
  passages, so they are easy in-corpus cases. False abstention on real user
  questions may differ.
- Abstention here means the answer refused. It does not check whether a
  non-refusing answer to an out-of-corpus question was right or wrong.
- The comparison with other entries' published abstention figures is not like for
  like: different corpus, questions and models.

## Reproduce

```bash
export NIYAM_DATA_DIR=/path/to/data
uv run python scripts/measure_abstention.py check
NIYAM_LLM_BACKEND=claude-cli NIYAM_LLM_CONCURRENCY=4 \
  uv run python scripts/measure_abstention.py run
uv run python scripts/measure_abstention.py summary
```

Raw answers go to `results/abstention/raw/` (about 530 KB, committed).
