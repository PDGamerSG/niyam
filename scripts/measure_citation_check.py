"""Measure the answer check on recorded answers the judge marked correct.

    NIYAM_DATA_DIR=/path/to/data uv run python scripts/measure_citation_check.py \
        --runs /path/to/results/runs/test-answers --retrievers graph hybrid

For every recorded answer with `grade.correct == true`, the passages the answer saw
are rebuilt from the recorded pids, in the recorded order, as a `Retrieval`. That is
the object `/ask` passes to `check_answer`, so the numbering [P1], [P2], ... is the
same. The script reports:

1. False negatives: correct answers whose check has `ok == false`, with the reason
   (the unsupported term, figure or citation that caused it).
2. Broken answers: in each correct answer one figure that a cited passage holds is
   changed to a value no retrieved passage holds (13 becomes 14, 3.8.1 becomes 3.8.2,
   15,000 becomes 16,000). A broken answer is caught when its check has
   `ok == false`, and caught for the change when the changed figure is itself
   reported.
3. Unrelated passages: each correct answer checked against the retrieved passages
   of another question, so no tag points at a passage that backs it. Caught when
   `ok == false`.

`--baseline` takes another copy of citation_check.py, for example the one on main,
and measures it on the same answers and the same broken answers.

It reads only local files. No database, network or model call.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from niyam.config import get_settings
from niyam.data.loaders import load_corpus, load_items
from niyam.trust.citation_check import check_answer
from niyam.types import Passage, Retrieval, RetrievedPassage

_TAG = re.compile(r"\[\s*P?\s*\d+(?:\s*,\s*P?\s*\d+)*\s*\]", re.I)
_TOKEN = re.compile(r"(?<![\w.,])\d+(?:,\d{3})*(?:\.\d+)*(?![\w]|[.,]\d)")
# Numbers that only order a list in the text ("(1) ... and (2) ..."). Not a figure.
_ENUMERATOR = re.compile(r"(?:^|(?<=[\s:;,]))\(\d{1,2}\)(?=\s)")
_LONG_TAG = re.compile(r"\[\s*P\s*\d+[^\[\]\n]{0,80}\]", re.I)
_P_NUMBER = re.compile(r"(?<![A-Za-z])P\s*(\d+)", re.I)


def _records(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _retrieval(record: dict, by_pid: dict[str, Passage], question: str = "") -> Retrieval:
    passages = [
        RetrievedPassage(passage=by_pid[pid], score=0.0, rank=i)
        for i, pid in enumerate(record["pids"], start=1)
        if pid in by_pid
    ]
    return Retrieval(question=question, retriever=record["retriever"], passages=passages)


def _reasons(check) -> list[str]:
    """Why a check is not ok, one label per problem, for counting."""
    if check.ok:
        return []
    reasons = []
    for item in check.unsupported_sentences:
        reasons += [f"term:{term}" for term in item.missing]
    reasons += [f"figure:{f.kind}:{f.figure}" for f in check.unsupported_figures]
    reasons += [f"unknown:{tag}" for tag in check.unknown_citations]
    if not reasons:
        reasons.append("cites nothing")
    return reasons


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text))


def _bump(token: str) -> str:
    if "," in token:  # 15,000 becomes 16,000
        first, _, rest = token.partition(",")
        return f"{int(first) + 1},{rest}"
    head, _, last = token.rpartition(".")
    bumped = str(int(last) + 1)
    return f"{head}.{bumped}" if head else bumped


def break_one_figure(answer: str, retrieval: Retrieval) -> tuple[str, str, str] | None:
    """Change the first figure a cited passage holds to one no retrieved passage holds.

    The new figure must not appear in the text or the number of any retrieved
    passage, cited or not, and a dotted number must not open one either (3.8.2 is
    not used when a passage is numbered 3.8.2.(1)). So whatever the check counts as
    cited, the broken figure is not backed. Returns (broken answer, old figure, new
    figure), or None when the answer has no such figure. Citation tags and list
    numbers are never changed.
    """
    numbers = {int(n) for tag in _LONG_TAG.findall(answer) for n in _P_NUMBER.findall(tag)}
    passages = [rp.passage for rp in retrieval.passages]
    held = _tokens("\n".join(p.text for i, p in enumerate(passages, 1) if i in numbers))
    taken = _tokens("\n".join(f"{p.passage_id}\n{p.text}" for p in passages))
    blank = _LONG_TAG.sub(lambda m: " " * len(m.group(0)), answer)
    blank = _TAG.sub(lambda m: " " * len(m.group(0)), blank)
    blank = re.sub(r"(?m)^\s*\d+[.)]\s", lambda m: " " * len(m.group(0)), blank)
    blank = _ENUMERATOR.sub(lambda m: " " * len(m.group(0)), blank)
    for m in _TOKEN.finditer(blank):
        old = m.group(0)
        if old not in held:
            continue
        new = _bump(old)
        if new in taken or any(t.startswith((new + ".", new + "(")) for t in taken):
            continue
        return answer[: m.start()] + new + answer[m.end() :], old, new
    return None


def _reported(check, new: str) -> bool:
    figures = any(new in f.figure for f in check.unsupported_figures)
    terms = any(
        new in term or term in new for s in check.unsupported_sentences for term in s.missing
    )
    return figures or terms


def _load(path: Path) -> Callable:
    """`check_answer` from another copy of the module, such as the version on main."""
    spec = importlib.util.spec_from_file_location("baseline_citation_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check_answer


def _level(check) -> str:
    return getattr(check, "level", "pass" if check.ok else "fail")


def _other_question(records: list[tuple[str, dict, Retrieval]], index: int) -> Retrieval:
    """The retrieval of a record half the list away that answers a different question."""
    item = records[index][1]["item_id"]
    for step in range(len(records)):
        _, record, retrieval = records[(index + len(records) // 2 + step) % len(records)]
        if record["item_id"] != item:
            return retrieval
    return Retrieval(question="", retriever="none", passages=[])


def measure(check, records: list[tuple[str, dict, Retrieval]], examples: int = 0) -> dict:
    """Counts for one version of the check over (retriever, record, retrieval) rows."""
    by_retriever: dict[str, Counter] = {}
    reasons: Counter[str] = Counter()
    shown: list[tuple[str, str, list[str]]] = []
    for index, (name, record, retrieval) in enumerate(records):
        row = by_retriever.setdefault(name, Counter())
        answer = record["answer"]["text"]
        result = check(answer, retrieval)
        row["correct"] += 1
        row[f"level_{_level(result)}"] += 1
        if not result.ok:
            row["not_ok"] += 1
            found = _reasons(result)
            reasons.update(_kind(r) for r in dict.fromkeys(found))
            if len(shown) < examples:
                shown.append((name, answer, found))
        # The same answer against the passages of another question: every tag now
        # points at a passage that does not back it.
        other = _other_question(records, index)
        row["unrelated"] += 1
        row["unrelated_caught"] += not check(answer, other).ok
        change = break_one_figure(answer, retrieval)
        if change is None:
            continue
        text, _, new = change
        broken = check(text, retrieval)
        row["broken"] += 1
        row[f"broken_level_{_level(broken)}"] += 1
        if not broken.ok:
            row["broken_caught"] += 1
            row["broken_caught_for_change"] += _reported(broken, new)
    return {"by_retriever": by_retriever, "reasons": reasons, "examples": shown}


def _print(label: str, counts: dict) -> None:
    print(f"== {label}")
    total: Counter = Counter()
    for name, row in counts["by_retriever"].items():
        total.update(row)
        _row(name, row)
    _row("all", total)
    print("  reasons (answers with at least one, by kind):")
    for reason, count in counts["reasons"].most_common(25):
        print(f"    {count:5}  {reason}")
    for name, answer, found in counts["examples"]:
        print(f"\n--- {name}: {found}\n{answer}")
    print()


def _row(name: str, row: Counter) -> None:
    correct, bad = row["correct"], row["not_ok"]
    levels = {k[6:]: v for k, v in sorted(row.items()) if k.startswith("level_")}
    broken_levels = {k[13:]: v for k, v in sorted(row.items()) if k.startswith("broken_level_")}
    print(
        f"  {name:13} correct {correct:4}  not ok {bad:4} ({bad / max(correct, 1):6.1%})"
        f"  levels {levels}"
    )
    print(
        f"  {'':13} broken  {row['broken']:4}  caught {row['broken_caught']:4}"
        f" ({row['broken_caught'] / max(row['broken'], 1):6.1%})"
        f"  caught for the change {row['broken_caught_for_change']:4}  levels {broken_levels}"
    )
    print(
        f"  {'':13} unrelated passages {row['unrelated']:4}  caught {row['unrelated_caught']:4}"
        f" ({row['unrelated_caught'] / max(row['unrelated'], 1):6.1%})"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--runs", type=Path, required=True, help="Folder of <retriever>.jsonl")
    parser.add_argument("--retrievers", nargs="+", default=["graph", "hybrid"])
    parser.add_argument(
        "--baseline", type=Path, help="Another citation_check.py to measure on the same answers"
    )
    parser.add_argument("--examples", type=int, default=0, help="Print this many failures")
    parser.add_argument("--json", type=Path, help="Also write the counts here")
    args = parser.parse_args()

    corpus_dir = get_settings().corpus_dir
    by_pid = {p.pid: p for p in load_corpus(corpus_dir)}
    questions = {}
    for split in ("test", "dev"):
        if (corpus_dir / f"{split}.jsonl").exists():
            questions.update({i.item_id: i.question for i in load_items(corpus_dir, split)})
    rows = [
        (name, record, _retrieval(record, by_pid, questions.get(record["item_id"], "")))
        for name in args.retrievers
        for record in _records(args.runs / f"{name}.jsonl")
        if (record.get("grade") or {}).get("correct")
    ]
    results = {}
    if args.baseline:
        results["baseline"] = measure(_load(args.baseline), rows, args.examples)
        _print(f"baseline ({args.baseline})", results["baseline"])
    results["current"] = measure(check_answer, rows, args.examples)
    _print("current (niyam.trust.citation_check)", results["current"])
    if args.json:
        payload = {
            label: {"by_retriever": r["by_retriever"], "reasons": dict(r["reasons"])}
            for label, r in results.items()
        }
        args.json.write_text(json.dumps(payload, indent=2))


def _kind(reason: str) -> str:
    """Group reasons: a term by the word itself, a figure by its kind."""
    if reason.startswith("figure:"):
        return ":".join(reason.split(":")[:2])
    if reason.startswith("unknown:"):
        return "unknown citation"
    return reason


if __name__ == "__main__":
    main()
