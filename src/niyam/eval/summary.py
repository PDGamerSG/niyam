"""Aggregate completed records in split order so paired comparisons stay aligned."""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from niyam.eval.metrics import bootstrap_ci, estimate, mcnemar, retrieval_metrics
from niyam.types import BenchmarkItem

CONTROLS = (("hybrid", "graph_hybrid"), ("bm25", "graph"))


def observations(item: BenchmarkItem, record: dict, k: int) -> dict[str, float]:
    values = retrieval_metrics(item, record["pids"], k)
    values["retrieval_ms"] = record["retrieval"]["latency_ms"]
    if record["grade"] is not None:
        usage = record["answer"]["usage"]
        values.update(
            accuracy=float(record["grade"]["correct"]),
            cost_usd=usage["cost_usd"],
            total_ms=values["retrieval_ms"] + usage["latency_ms"],
        )
    return values


def _aggregate(rows: list[dict], *, intervals: bool = False) -> dict:
    result = {"count": len(rows), "metrics": {}}
    if intervals:
        result["ci95"] = {}
    for key in rows[0]:
        values = [row[key] for row in rows]
        for percentile in (50, 95) if key.endswith("_ms") else (None,):
            name = f"{key}_p{percentile}" if percentile else key
            result["metrics"][name] = estimate(np.asarray(values), percentile)
            if intervals:
                result["ci95"][name] = bootstrap_ci(values, percentile)
    return result


def summarize(items: list[BenchmarkItem], runs: dict[str, dict], k: int) -> dict:
    pipelines = {}
    outcomes = {}
    for name, records in runs.items():
        rows = [observations(item, records[item.item_id], k) for item in items]
        outcomes[name] = rows
        pipeline = _aggregate(rows, intervals=True)
        if "accuracy" in rows[0]:
            pipeline["judge_cost_usd"] = sum(
                records[item.item_id]["grade"]["usage"]["cost_usd"] for item in items
            )
        for attr in ("method", "difficulty_tier"):
            groups = defaultdict(list)
            for item, row in zip(items, rows, strict=True):
                groups[getattr(item, attr) or "unknown"].append(row)
            pipeline[f"by_{attr}"] = {
                label: _aggregate(group) for label, group in sorted(groups.items())
            }
        pipelines[name] = pipeline

    comparisons = []
    for control, walk in CONTROLS:
        if control not in outcomes or walk not in outcomes:
            continue
        for metric in (f"Both@{k}", "accuracy"):
            if metric in outcomes[control][0]:
                test = mcnemar(
                    [row[metric] for row in outcomes[control]],
                    [row[metric] for row in outcomes[walk]],
                )
                comparisons.append(dict(control=control, walk=walk, metric=metric, **test))
    return {"pipelines": pipelines, "comparisons": comparisons}
