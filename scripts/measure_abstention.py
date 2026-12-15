"""Measure whether each pipeline refuses when the corpus cannot answer.

    NIYAM_DATA_DIR=/path/to/data uv run python scripts/measure_abstention.py check
    NIYAM_DATA_DIR=/path/to/data uv run python scripts/measure_abstention.py run \
        --retrievers vector hybrid graph graph_adaptive
    NIYAM_DATA_DIR=/path/to/data uv run python scripts/measure_abstention.py summary

Questions: the 40 hand-written out-of-corpus questions in
results/abstention/questions.jsonl, plus 40 in-corpus controls drawn from the
ObliQA-XRef dev split with a fixed seed (CONTROL_SEED).

`check` prints, for each out-of-corpus question, the question words that occur in
no passage and the top BM25 passages, so a covered question can be found and
replaced. It reads local files only.

`run` retrieves with the registered retrievers and answers with the project's
answerer (same model, same published prompt). Retrieval runs one question at a
time, to read the HydraDB node gently; answers run NIYAM_LLM_CONCURRENCY at a time.
Records go to results/abstention/raw/<retriever>.jsonl and a rerun resumes.

The classification rule was written before any answer was seen:

1. Abstained when the parsed answer has `abstained == true` (the answer begins with
   the prompt's own marker "INSUFFICIENT:"), or the marker "INSUFFICIENT" appears
   anywhere in the answer text.
2. Otherwise, if the answer matches AMBIGUOUS (phrases such as "do not contain",
   "not provided", "no information"), the judge model classifies it with
   CLASSIFY_PROMPT, and the reply ABSTAINED or ANSWERED decides.
3. Otherwise answered.

`summary` writes results/abstention/summary.json with, per retriever: abstention
rate on out-of-corpus questions, false abstention on controls, the share of
out-of-corpus questions whose coverage note named a missing term, and the what-if
where a non-empty coverage note also counts as an abstention.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from niyam.config import get_settings
from niyam.data.loaders import load_corpus, load_items
from niyam.trust.coverage import build_vocabulary, missing_terms, note

OUT = Path("results/abstention")
QUESTIONS = OUT / "questions.jsonl"
RAW = OUT / "raw"
CONTROL_SEED = 20261215
N_CONTROLS = 40
K = 10

ABSTAIN_MARKER = "INSUFFICIENT"
AMBIGUOUS = re.compile(
    r"(do(es)? not (contain|provide|include|mention|address|cover|specify)"
    r"|not (provided|included|mentioned|addressed|covered|specified) in the passages"
    r"|no (information|passage)|cannot be answered|unable to answer)",
    re.I,
)
CLASSIFY_PROMPT = """\
You classify one answer to a regulatory question. The answer was written from a set \
of passages. Reply with one word.
ABSTAINED: the answer declines, saying the passages do not hold what the question asks.
ANSWERED: the answer gives a substantive answer to the question, even if it notes gaps."""


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def questions(settings) -> list[dict]:
    """The 40 out-of-corpus questions, then the 40 seeded dev controls."""
    rows = [dict(r, kind="out_of_corpus") for r in _read(QUESTIONS)]
    dev = load_items(settings.corpus_dir, "dev")
    picked = random.Random(CONTROL_SEED).sample(dev, N_CONTROLS)
    rows += [
        {"id": f"ctl-{item.item_id}", "question": item.question, "kind": "control"}
        for item in picked
    ]
    return rows


def classify_text(text: str, flagged: bool) -> str:
    """'abstained', 'answered' or 'ambiguous' by the fixed rule (steps 1 to 3)."""
    if flagged or ABSTAIN_MARKER in text:
        return "abstained"
    if AMBIGUOUS.search(text):
        return "ambiguous"
    return "answered"


def cmd_check(args) -> None:
    from niyam.retrieve.registry import build_retriever

    settings = get_settings()
    passages = load_corpus(settings.corpus_dir)
    words = build_vocabulary(p.text for p in passages)
    bm25 = build_retriever("bm25", passages)
    for row in _read(QUESTIONS):
        missing = missing_terms(row["question"], words)
        hits = bm25.retrieve(row["question"], k=3).passages
        print(f"{row['id']} missing={missing}")
        print(f"   Q: {row['question']}")
        for hit in hits:
            snippet = " ".join(hit.passage.text.split())[:160]
            print(f"   {hit.score:6.2f} {hit.passage.pid}: {snippet}")


def _judge(client, settings, question: str, text: str) -> str:
    user = f"Question:\n{question}\n\nAnswer:\n{text}"
    reply, _ = client.complete(CLASSIFY_PROMPT, user, model=settings.judge_model, max_tokens=16)
    return "abstained" if "ABSTAINED" in reply.upper() else "answered"


def cmd_run(args) -> None:
    from niyam.answer import build_answerer
    from niyam.answer.llm import LLMClient
    from niyam.retrieve.registry import build_retriever

    settings = get_settings()
    passages = load_corpus(settings.corpus_dir)
    words = build_vocabulary(p.text for p in passages)
    rows = questions(settings)
    client = LLMClient(settings)
    answerer = build_answerer(settings, client=client)
    RAW.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    streams = {}
    retrievers = {}
    pending = {}
    for name in args.retrievers:
        path = RAW / f"{name}.jsonl"
        done = {r["id"] for r in _read(path)} if path.exists() else set()
        pending[name] = [r for r in rows if r["id"] not in done]
        if pending[name]:
            retrievers[name] = build_retriever(name, passages)
            streams[name] = path.open("a", encoding="utf-8")

    def work(name, row, retrieval):
        answer = answerer.answer(row["question"], retrieval)
        label = classify_text(answer.text, answer.abstained)
        judged = label == "ambiguous"
        if judged:
            label = _judge(client, settings, row["question"], answer.text)
        missing = missing_terms(row["question"], words)
        record = {
            "retriever": name,
            "id": row["id"],
            "kind": row["kind"],
            "pids": retrieval.pids,
            "answer": answer.text[:1500],
            "parsed_abstained": answer.abstained,
            "label": label,
            "judged": judged,
            "missing_terms": missing,
            "coverage_note": note(missing),
        }
        with lock:
            streams[name].write(json.dumps(record, ensure_ascii=False) + "\n")
            streams[name].flush()

    # Questions go round the retrievers in turn, so a stopped run leaves every
    # retriever with about the same number of answers. One shared pool of workers.
    with ThreadPoolExecutor(settings.llm_concurrency) as pool:
        futures = []
        for index in range(len(rows)):
            for name in retrievers:
                if index < len(pending[name]):
                    row = pending[name][index]
                    retrieval = retrievers[name].retrieve(row["question"], k=K)
                    futures.append(pool.submit(work, name, row, retrieval))
        for future in as_completed(futures):
            if error := future.exception():
                print(f"error: {error}", file=sys.stderr)
    for stream in streams.values():
        stream.close()


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def cmd_summary(args) -> None:
    table = {}
    for path in sorted(RAW.glob("*.jsonl")):
        recs = _read(path)
        ooc = [r for r in recs if r["kind"] == "out_of_corpus"]
        ctl = [r for r in recs if r["kind"] == "control"]

        def abst(r):
            return r["label"] == "abstained"

        def abst_or_note(r):
            return abst(r) or bool(r["coverage_note"])

        table[path.stem] = {
            "n_out_of_corpus": len(ooc),
            "n_control": len(ctl),
            "abstention_out_of_corpus": _rate(sum(map(abst, ooc)), len(ooc)),
            "false_abstention_control": _rate(sum(map(abst, ctl)), len(ctl)),
            "coverage_note_share_out_of_corpus": _rate(
                sum(bool(r["coverage_note"]) for r in ooc), len(ooc)
            ),
            "coverage_note_share_control": _rate(
                sum(bool(r["coverage_note"]) for r in ctl), len(ctl)
            ),
            "what_if_abstention_out_of_corpus": _rate(sum(map(abst_or_note, ooc)), len(ooc)),
            "what_if_false_abstention_control": _rate(sum(map(abst_or_note, ctl)), len(ctl)),
            "judged_ambiguous": sum(r["judged"] for r in recs),
            "parsed_marker": sum(r["parsed_abstained"] for r in recs),
        }
    settings = get_settings()
    summary = {
        "answer_model": settings.answer_model,
        "judge_model_for_ambiguous": settings.judge_model,
        "k": K,
        "control_seed": CONTROL_SEED,
        "control_ids": [r["id"] for r in questions(settings) if r["kind"] == "control"],
        "retrievers": table,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(table, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(func=cmd_check)
    run = sub.add_parser("run")
    run.add_argument(
        "--retrievers", nargs="+", default=["vector", "hybrid", "graph", "graph_adaptive"]
    )
    run.set_defaults(func=cmd_run)
    sub.add_parser("summary").set_defaults(func=cmd_summary)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
