"""Side-by-side comparison data from the recorded test answers, with no model call.

    uv run python scripts/export_compare.py

Reads the recorded answer and judge runs in results/runs/<tag>/ (kept out of git) and
writes two committed files:

- results/test-by-rulebook.json: answer accuracy per rulebook for each pipeline, grouped
  by the rulebook of the question's citing passage, and how many rulebooks the graph
  pipeline wins, ties or loses against vector RAG and hybrid search.
- web/src/data/compare.json: the same summary, the paired win and loss counts, and a
  fixed set of questions where the graph answered correctly and vector RAG did not,
  with both answers, the judge's reasons and the citation the graph followed.

Every number comes from the same runs as docs/BENCHMARK.md: one answer model, one
prompt and one judge for every pipeline. The examples are chosen by a fixed rule (see
`pick_examples`), not by hand.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from niyam.config import get_settings  # noqa: E402
from niyam.data import load_corpus, load_items  # noqa: E402
from niyam.graph.aliases import ALIASES  # noqa: E402

PIPELINES = ("vector", "bm25", "hybrid", "graph", "graph_hybrid")
EXAMPLES = 12
QUOTE = 600


def load_run(results: Path, tag: str, name: str) -> dict[str, dict]:
    path = results / "runs" / tag / f"{name}.jsonl"
    if not path.exists():
        raise SystemExit(f"missing {path}: run `niyam eval run --tag {tag}` first")
    return {row["item_id"]: row for row in map(json.loads, path.open())}


def correct(row: dict) -> bool:
    return str(row["grade"]["correct"]).lower() == "true"


_DOCS = {
    d["id"]: d.get("short") or d["name"]
    for d in json.loads((ROOT / "web" / "src" / "data" / "documents.json").read_text())
}


def rulebook(doc: int) -> str:
    names = ALIASES.get(doc)
    return names[0] if names else _DOCS.get(doc, f"Document {doc}")


def paired(runs: dict, items, control: str, walk: str) -> dict:
    counts = {"both_right": 0, "walk_only": 0, "control_only": 0, "both_wrong": 0}
    for item in items:
        a, b = correct(runs[control][item.item_id]), correct(runs[walk][item.item_id])
        key = (
            "both_right" if a and b else "walk_only" if b else "control_only" if a else "both_wrong"
        )
        counts[key] += 1
    return {"control": control, "walk": walk, **counts}


def by_rulebook(runs: dict, items, by_pid: dict) -> list[dict]:
    groups: dict[int, list] = defaultdict(list)
    for item in items:
        groups[by_pid[item.source_pid].document_id].append(item)
    rows = []
    for doc, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        accuracy = {
            name: sum(correct(runs[name][i.item_id]) for i in group) / len(group)
            for name in PIPELINES
        }
        rows.append(
            {
                "document_id": doc,
                "rulebook": rulebook(doc),
                "questions": len(group),
                **{"accuracy": accuracy},
            }
        )
    return rows


def tally(rows: list[dict], walk: str, control: str) -> dict:
    wins = sum(r["accuracy"][walk] > r["accuracy"][control] for r in rows)
    ties = sum(r["accuracy"][walk] == r["accuracy"][control] for r in rows)
    return {
        "walk": walk,
        "control": control,
        "rulebooks": len(rows),
        "won": wins,
        "tied": ties,
        "lost": len(rows) - wins - ties,
    }


def pick_examples(runs: dict, items, by_pid: dict) -> list[dict]:
    """Graph right, vector wrong, vector missed the cited rule, graph reached it by a
    citation, the graph's answer cites both gold passages; shortest questions first,
    one per citation pair."""
    chosen, pairs = [], set()
    for item in sorted(items, key=lambda i: (len(i.question), i.item_id)):
        g, v = runs["graph"][item.item_id], runs["vector"][item.item_id]
        if not correct(g) or correct(v):
            continue
        gold = (item.source_pid, item.target_pid)
        if item.target_pid in v["pids"][:10] or not set(gold) <= set(g["pids"]):
            continue
        k = g["pids"].index(item.target_pid)
        if g["origins"][k] == "seed":
            continue
        tags = set(map(int, re.findall(r"\[P(\d+)\]", g["answer"]["text"])))
        cited = {g["pids"][t - 1] for t in tags if 0 < t <= len(g["pids"])}
        if not set(gold) <= cited or gold in pairs or len(item.question) > 280:
            continue
        pairs.add(gold)
        step = next(
            (
                s
                for s in g["paths"][k]
                if s.get("to_pid") == item.target_pid or s.get("from_pid") == item.target_pid
            ),
            (g["paths"][k] or [{}])[-1],
        )

        def rule(pid: str) -> dict:
            p = by_pid[pid]
            return {
                "pid": pid,
                "label": f"{rulebook(p.document_id)} {p.passage_id}",
                "quote": p.text[:QUOTE],
            }

        chosen.append(
            {
                "item_id": item.item_id,
                "question": item.question,
                "reference": item.expected_answer,
                "citing_rule": rule(item.source_pid),
                "cited_rule": rule(item.target_pid),
                "citation": step.get("citation") or "",
                "graph": {
                    "answer": g["answer"]["text"],
                    "correct": True,
                    "judge": g["grade"]["rationale"],
                    "found_cited_rule": True,
                    "cited_rule_rank": k + 1,
                },
                "vector": {
                    "answer": v["answer"]["text"],
                    "correct": False,
                    "judge": v["grade"]["rationale"],
                    "found_cited_rule": False,
                    "found_citing_rule": item.source_pid in v["pids"][:10],
                },
            }
        )
        if len(chosen) == EXAMPLES:
            break
    return chosen


def main() -> None:
    settings = get_settings()
    results = ROOT / "results"
    items = load_items(settings.corpus_dir, "test")
    by_pid = {p.pid: p for p in load_corpus(settings.corpus_dir)}
    runs = {name: load_run(results, "test-answers", name) for name in PIPELINES}
    rows = by_rulebook(runs, items, by_pid)
    summary = {
        "split": "test",
        "questions": len(items),
        "source": "results/runs/test-answers (the published answer run, docs/BENCHMARK.md)",
        "paired": [
            paired(runs, items, "vector", "graph"),
            paired(runs, items, "hybrid", "graph"),
            paired(runs, items, "bm25", "graph"),
        ],
        "rulebook_tally": [tally(rows, "graph", "vector"), tally(rows, "graph", "hybrid")],
        "by_rulebook": rows,
    }
    (results / "test-by-rulebook.json").write_text(json.dumps(summary, indent=1) + "\n")
    compare = {**summary, "examples": pick_examples(runs, items, by_pid)}
    out = ROOT / "web" / "src" / "data" / "compare.json"
    out.write_text(json.dumps(compare, indent=1) + "\n")
    for t in summary["rulebook_tally"]:
        print(
            f"{t['walk']} vs {t['control']}: won {t['won']}, tied {t['tied']}, "
            f"lost {t['lost']} of {t['rulebooks']} rulebooks"
        )
    for p in summary["paired"]:
        print(p)
    print(f"{len(compare['examples'])} examples -> {out}")


if __name__ == "__main__":
    main()
