"""Write the static data the web app ships with.

    uv run python scripts/export_web_data.py

Outputs, all built from files already in the repository or downloaded by `make data`:

- web/public/data/graph.json   every passage as a point and every resolved citation as
                               an edge, laid out by document. Drawn on the home page.
- web/src/data/documents.json  the 40 rulebooks: id, name, short name, passage count.
- web/src/data/benchmark.json  retrieval results on the official test split.
- web/src/data/examples.json   worked questions from the test split with the graph
                               pipeline's recorded answer and the BM25 answer beside it.

The graph is resolved from the corpus text with the same resolver that builds HydraDB,
so no database is needed. Nothing here calls a paid API.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from niyam.data.loaders import load_corpus, load_items
from niyam.graph.aliases import ALIASES
from niyam.graph.citations import Resolver

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "adgm"
RESULTS = ROOT / "results"
WEB = ROOT / "web"
GRID = 4000  # positions are integers in [0, GRID]
QUOTE = 900


def doc_names(passages):
    """Name and short name per document. Documents without a known name get their number."""
    names = {}
    for doc in sorted({p.document_id for p in passages}):
        if doc in ALIASES:
            names[doc] = (ALIASES[doc][-1], ALIASES[doc][0] if len(ALIASES[doc]) > 1 else "")
        else:
            names[doc] = (f"ADGM document {doc}", f"Doc {doc}")
    return names


def layout(passages, edges):
    """Each document is a sunflower disc; discs are packed by size and pulled by citations."""
    by_doc: dict[int, list[int]] = defaultdict(list)
    for i, p in enumerate(passages):
        by_doc[p.document_id].append(i)
    docs = sorted(by_doc, key=lambda d: -len(by_doc[d]))
    spacing = 1.0
    radius = {d: spacing * math.sqrt(len(by_doc[d])) + 2.5 for d in docs}

    # Document centres: golden-angle spiral by size, then relax overlaps and pull cited pairs.
    golden = math.pi * (3 - math.sqrt(5))
    centre = {}
    for rank, d in enumerate(docs):
        r = 22 * math.sqrt(rank)
        centre[d] = [r * math.cos(rank * golden), r * math.sin(rank * golden)]
    doc_of = [p.document_id for p in passages]
    weight = Counter()
    for a, b in edges:
        da, db = doc_of[a], doc_of[b]
        if da != db:
            weight[tuple(sorted((da, db)))] += 1
    for step in range(600):
        cool = 1 - step / 600
        move = {d: [0.0, 0.0] for d in docs}
        for (a, b), w in weight.items():
            dx, dy = centre[b][0] - centre[a][0], centre[b][1] - centre[a][1]
            dist = math.hypot(dx, dy) or 1
            pull = 0.002 * math.log1p(w) * dist * cool
            move[a][0] += dx / dist * pull
            move[a][1] += dy / dist * pull
            move[b][0] -= dx / dist * pull
            move[b][1] -= dy / dist * pull
        for i, a in enumerate(docs):
            for b in docs[i + 1 :]:
                dx, dy = centre[b][0] - centre[a][0], centre[b][1] - centre[a][1]
                dist = math.hypot(dx, dy) or 0.01
                gap = radius[a] + radius[b] + 4 - dist
                if gap > 0:
                    push = gap / 2
                    move[a][0] -= dx / dist * push
                    move[a][1] -= dy / dist * push
                    move[b][0] += dx / dist * push
                    move[b][1] += dy / dist * push
        for d in docs:
            centre[d][0] += move[d][0] - centre[d][0] * 0.004 * cool
            centre[d][1] += move[d][1] - centre[d][1] * 0.004 * cool

    xy = [(0.0, 0.0)] * len(passages)
    for d in docs:
        cx, cy = centre[d]
        for k, i in enumerate(by_doc[d]):
            r = spacing * math.sqrt(k + 0.5)
            xy[i] = (cx + r * math.cos(k * golden), cy + r * math.sin(k * golden))

    xs, ys = [x for x, _ in xy], [y for _, y in xy]
    lo_x, lo_y = min(xs), min(ys)
    span = max(max(xs) - lo_x, max(ys) - lo_y)
    scale = GRID / span
    points = [(round((x - lo_x) * scale), round((y - lo_y) * scale)) for x, y in xy]
    centres = {
        d: (
            round((centre[d][0] - lo_x) * scale),
            round((centre[d][1] - lo_y) * scale),
            round(radius[d] * scale),
        )
        for d in docs
    }
    return points, centres


def export_graph(passages):
    index = {p.pid: i for i, p in enumerate(passages)}
    resolver = Resolver(passages)
    edges = []
    mentions = resolved = 0
    for p in passages:
        found, total, ok = resolver.resolve(p)
        mentions += total
        resolved += ok
        edges.extend((index[e.from_pid], index[e.to_pid]) for e in found)
    points, centres = layout(passages, edges)
    names = doc_names(passages)
    counts = Counter(p.document_id for p in passages)
    docs = [
        {
            "id": d,
            "name": names[d][0],
            "short": names[d][1],
            "passages": counts[d],
            "x": centres[d][0],
            "y": centres[d][1],
            "r": centres[d][2],
        }
        for d in sorted(counts)
    ]
    doc_index = {d["id"]: i for i, d in enumerate(docs)}
    graph = {
        "grid": GRID,
        "docs": docs,
        "xy": [v for pt in points for v in pt],
        "doc": [doc_index[p.document_id] for p in passages],
        "ids": [p.passage_id for p in passages],
        "edges": [v for e in edges for v in e],
        "mentions": mentions,
        "resolved": resolved,
    }
    names_out = WEB / "src" / "data" / "documents.json"
    names_out.parent.mkdir(parents=True, exist_ok=True)
    names_out.write_text(
        json.dumps([{k: d[k] for k in ("id", "name", "short", "passages")} for d in docs], indent=1)
    )
    out = WEB / "public" / "data" / "graph.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(graph, separators=(",", ":")))
    print(f"graph: {len(passages)} passages, {len(edges)} edges -> {out}")
    return docs


def export_benchmark():
    data = json.loads((RESULTS / "test-retrieval.json").read_text())
    stats = json.loads((RESULTS / "graph_stats.json").read_text())
    keep = (
        "Recall@10",
        "Both@10",
        "SRC-only@10",
        "TGT-only@10",
        "Neither@10",
        "nDCG@10",
        "MAP@10",
        "retrieval_ms_p50",
        "retrieval_ms_p95",
    )
    def entry(run, keys):
        return {
            "count": run["count"],
            "metrics": {k: run["metrics"][k] for k in keys if k in run["metrics"]},
            "ci95": {k: run["ci95"][k] for k in keys if k in run.get("ci95", {})},
            "by_method": {m: v["metrics"]["Both@10"] for m, v in run.get("by_method", {}).items()},
        }

    pipelines = {name: entry(run, keep) for name, run in data["pipelines"].items()}
    # The adaptive walk ran later, in its own answer run. Its retrieval latency was
    # measured while other jobs loaded the same HydraDB node, so it is left out.
    adaptive_path = RESULTS / "test-answers-adaptive.json"
    adaptive = json.loads(adaptive_path.read_text()) if adaptive_path.exists() else None
    if adaptive:
        no_time = tuple(k for k in keep if not k.startswith("retrieval_ms"))
        for name, run in adaptive["pipelines"].items():
            pipelines.setdefault(name, entry(run, no_time))
    # Answer accuracy from the answer and judge runs (same model, prompt and backend).
    for path in (RESULTS / "test-answers.json", adaptive_path):
        if not path.exists():
            continue
        for name, run in json.loads(path.read_text())["pipelines"].items():
            if name in pipelines and "accuracy" in run["metrics"]:
                pipelines[name]["metrics"]["accuracy"] = run["metrics"]["accuracy"]
                pipelines[name]["ci95"]["accuracy"] = run["ci95"]["accuracy"]
    out = WEB / "src" / "data" / "benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "split": data["split"],
                "count": data["count"],
                "passages": data["passages"],
                "k": data["k"],
                "pipelines": pipelines,
                "comparisons": data["comparisons"],
                "published": data["published_adgm_both_at_10"],
                "graph": stats,
            },
            indent=1,
        )
    )
    print(f"benchmark -> {out}")


def _runs(name):
    path = RESULTS / "runs" / "test-answers" / f"{name}.jsonl"
    if not path.exists():
        return {}
    return {row["item_id"]: row for row in map(json.loads, path.open())}


def export_examples(passages, docs, limit=6):
    by_pid = {p.pid: p for p in passages}
    short = {d["id"]: d["short"] or d["name"] for d in docs}
    items = {i.item_id: i for i in load_items(CORPUS, "test")}
    graph, bm25 = _runs("graph"), _runs("bm25")
    chosen = []
    pairs = set()
    for item_id, row in graph.items():
        item = items.get(item_id)
        other = bm25.get(item_id)
        if not item or not other or not row.get("grade", {}).get("correct"):
            continue
        if other.get("grade", {}).get("correct"):
            continue
        gold = {item.source_pid, item.target_pid}
        if not gold <= set(row["pids"]) or gold <= set(other["pids"]):
            continue
        walked = any(
            o != "seed" for pid, o in zip(row["pids"], row["origins"], strict=True) if pid in gold
        )
        tags = set(map(int, re.findall(r"\[P(\d+)\]", row["answer"]["text"])))
        cited = {row["pids"][t - 1] for t in tags if 0 < t <= len(row["pids"])}
        if not walked or not gold <= cited or len(item.question) > 260:
            continue
        if (item.source_pid, item.target_pid) in pairs:
            continue
        pairs.add((item.source_pid, item.target_pid))
        chosen.append((item, row, other))
    chosen.sort(key=lambda c: len(c[0].question))
    examples = []
    for item, row, other in chosen[:limit]:

        def passage(pid, origin="", path=()):
            p = by_pid[pid]
            return {
                "pid": pid,
                "document_id": p.document_id,
                "document": short.get(p.document_id, ""),
                "passage_id": p.passage_id,
                "quote": p.text[:QUOTE],
                "origin": origin,
                "path": list(path),
            }

        retrieved = [
            passage(
                pid,
                origin,
                [
                    {
                        k: s[k]
                        for k in ("from_pid", "relation", "to_pid", "evidence", "citation")
                        if k in s
                    }
                    for s in steps
                ],
            )
            for pid, origin, steps in zip(row["pids"], row["origins"], row["paths"], strict=True)
        ]
        examples.append(
            {
                "item_id": item.item_id,
                "question": item.question,
                "source_pid": item.source_pid,
                "target_pid": item.target_pid,
                "answer": row["answer"]["text"],
                "usage": row["answer"].get("usage", {}),
                "retrieval_ms": row.get("retrieval", {}).get("latency_ms"),
                "passages": retrieved,
                "bm25": {
                    "answer": other["answer"]["text"],
                    "found": [
                        pid for pid in (item.source_pid, item.target_pid) if pid in other["pids"]
                    ],
                },
                "source": passage(item.source_pid),
                "target": passage(item.target_pid),
            }
        )
    out = WEB / "src" / "data" / "examples.json"
    out.write_text(json.dumps(examples, indent=1))
    print(f"examples: {len(examples)} of {len(chosen)} candidates -> {out}")


def main():
    passages = load_corpus(CORPUS)
    docs = export_graph(passages)
    export_benchmark()
    export_examples(passages, docs)


if __name__ == "__main__":
    main()
