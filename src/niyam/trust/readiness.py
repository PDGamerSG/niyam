"""Build quality report: SelfGraph's readiness lint over the regulation graph.

`graph.readiness()` reads every item in the namespace, writes nothing, and reports
counts plus lint such as `unsupported_fact` (a current relation with no evidence) and
`orphan_entity`. The graph build saves the report in results/graph_stats.json under
the key "readiness"; `niyam trust readiness` prints it.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

KEY = "readiness"
STATS_FILE = "graph_stats.json"


def summarize(report: Any) -> dict[str, Any]:
    """A JSON-ready summary of a SelfGraph `Readiness` result."""
    return {
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "ready": report.ready,
        "reachable": report.reachable,
        "error": report.error,
        "store": report.store,
        "namespace": report.namespace,
        "has_schema": report.has_schema,
        "counts": report.counts,
        "lint": {issue.code: issue.count for issue in report.lint},
        "lint_samples": {issue.code: list(issue.sample) for issue in report.lint},
    }


async def readiness_report(graph: Any) -> dict[str, Any]:
    """Run the lint on an async `SelfGraph` and summarize it."""
    return summarize(await graph.readiness())


def stats_path(results_dir: Path) -> Path:
    return Path(results_dir) / STATS_FILE


def load_saved(results_dir: Path) -> dict[str, Any] | None:
    """The report the last graph build saved, or None."""
    path = stats_path(results_dir)
    if not path.exists():
        return None
    return json.loads(path.read_text()).get(KEY)


def save(results_dir: Path, report: dict[str, Any]) -> Path:
    """Store a report under the readiness key, keeping the other build stats."""
    path = stats_path(results_dir)
    stats = json.loads(path.read_text()) if path.exists() else {}
    stats[KEY] = report
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stats, indent=2) + "\n")
    return path


def describe(report: dict[str, Any]) -> list[str]:
    """Plain text lines for the terminal."""
    counts = report.get("counts", {})
    lines = [
        f"namespace {report.get('namespace')} on {report.get('store')}, "
        f"checked {report.get('checked_at', 'unknown')}",
        f"ready: {report.get('ready')}  reachable: {report.get('reachable')}"
        + (f"  error: {report['error']}" if report.get("error") else ""),
        f"entities {counts.get('entities', 0)}, relations {counts.get('relations', 0)}, "
        f"decisions {counts.get('decisions', 0)}",
    ]
    for group in ("entity_types", "relation_types"):
        for kind, n in (counts.get(group) or {}).items():
            lines.append(f"  {kind}: {n}")
    lint = report.get("lint") or {}
    if not lint:
        lines.append("lint: no problems found")
    for code, n in lint.items():
        sample = ", ".join((report.get("lint_samples") or {}).get(code, [])[:3])
        lines.append(f"lint {code}: {n}" + (f"  e.g. {sample}" if sample else ""))
    return lines
