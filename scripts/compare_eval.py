"""Print the committed benchmark numbers next to a rerun, one row per pipeline.

    uv run python scripts/compare_eval.py results results/rerun

Reads every summary JSON that exists in both directories. A rerun that is still going, or
that was stopped, shows the summaries it has finished. Retrieval scores (Both@10, Recall@10,
AllGold@10) are deterministic for a given graph and index, so they should match exactly.
Answer accuracy goes through a model and a judge, so it moves by a point or two between runs.
Latency and cost depend on the machine and the model backend.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

COLUMNS = (
    ("Both@10", "pct"),
    ("AllGold@10", "pct"),
    ("Recall@10", "pct"),
    ("accuracy", "pct"),
    ("cost_usd", "usd"),
    ("retrieval_ms_p50", "ms"),
)


def _fmt(value: float | None, kind: str) -> str:
    if value is None:
        return "-"
    if kind == "pct":
        return f"{value * 100:.1f}%"
    if kind == "usd":
        return f"${value:.5f}"
    return f"{value:.1f} ms"


def compare(published: Path, rerun: Path) -> int:
    names = sorted(p.name for p in rerun.glob("*.json") if (published / p.name).is_file())
    if not names:
        print(f"No finished summaries in {rerun} yet. Run `make eval` first.")
        return 1
    for name in names:
        old = json.loads((published / name).read_text())
        new = json.loads((rerun / name).read_text())
        print(f"\n{name}: {new.get('count')} questions in the rerun, {old.get('count')} published")
        header = ["pipeline"] + [f"{col} (pub / rerun)" for col, _ in COLUMNS]
        rows = []
        for pipeline, data in new["pipelines"].items():
            before = old["pipelines"].get(pipeline, {}).get("metrics", {})
            after = data["metrics"]
            cells = [pipeline]
            for column, kind in COLUMNS:
                if column not in after and column not in before:
                    cells.append("")
                    continue
                cells.append(f"{_fmt(before.get(column), kind)} / {_fmt(after.get(column), kind)}")
            rows.append(cells)
        keep = [i for i in range(len(header)) if i == 0 or any(row[i] for row in rows)]
        table = [[header[i] for i in keep]] + [[row[i] for i in keep] for row in rows]
        widths = [max(len(row[i]) for row in table) for i in range(len(keep))]
        for row in table:
            cells = (cell.ljust(width) for cell, width in zip(row, widths, strict=True))
            print("  " + "  ".join(cells))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: compare_eval.py PUBLISHED_DIR RERUN_DIR")
    sys.exit(compare(Path(sys.argv[1]), Path(sys.argv[2])))
