"""ObliQA-XRef metrics for ranked passage IDs and paired question outcomes."""

from __future__ import annotations

from collections.abc import Sequence
from math import comb, log2

import numpy as np

from niyam.types import BenchmarkItem

BOOTSTRAP_SAMPLES = 2000
SEED = 13


def retrieval_metrics(item: BenchmarkItem, pids: Sequence[str], k: int = 10) -> dict[str, float]:
    """Score one ranking. Average over all questions, including empty rankings."""
    ranked = list(dict.fromkeys(pids))
    ranks = {pid: i for i, pid in enumerate(ranked, 1)}
    top = set(ranked[:k])
    src, tgt = item.source_pid in top, item.target_pid in top
    gold = set(item.gold_pids)
    # The official evaluator uses the later rank over the entire submitted run.
    pair_rr = 1 / max(ranks[p] for p in gold) if gold <= ranks.keys() else 0.0
    hits = [i for i, pid in enumerate(ranked[:10], 1) if pid in gold]
    ap = sum(n / rank for n, rank in enumerate(hits, 1)) / len(gold)
    dcg = sum(1 / log2(rank + 1) for rank in hits)
    ideal = sum(1 / log2(rank + 1) for rank in range(1, len(gold) + 1))
    return {
        f"Recall@{k}": len(gold & top) / len(gold),
        f"Both@{k}": float(src and tgt),
        f"SRC-only@{k}": float(src and not tgt),
        f"TGT-only@{k}": float(tgt and not src),
        f"Neither@{k}": float(not src and not tgt),
        "PairMRR": pair_rr,
        "MAP@10": ap,
        "nDCG@10": dcg / ideal,
    }


def general_metrics(gold_pids: Sequence[str], pids: Sequence[str], k: int = 10) -> dict:
    """Score one ranking against any number of gold passages.

    AllGold@k is 1 when every gold passage is in the top k. For a two-passage
    ObliQA-XRef question it equals Both@k.
    """
    gold = set(gold_pids)
    if not gold:
        raise ValueError("Expected at least one gold passage")
    ranked = list(dict.fromkeys(pids))
    top = set(ranked[:k])
    hits = [i for i, pid in enumerate(ranked[:10], 1) if pid in gold]
    ap = sum(n / rank for n, rank in enumerate(hits, 1)) / len(gold)
    dcg = sum(1 / log2(rank + 1) for rank in hits)
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(len(gold), 10) + 1))
    return {
        f"Recall@{k}": len(gold & top) / len(gold),
        f"AllGold@{k}": float(gold <= top),
        "MAP@10": ap,
        "nDCG@10": dcg / ideal,
    }


def estimate(values: np.ndarray, percentile: int | None = None) -> float:
    if percentile is None:
        return float(values.mean())
    return float(np.percentile(values, percentile))


def bootstrap_ci(values: Sequence[float], percentile: int | None = None) -> tuple[float, float]:
    """Deterministic question bootstrap for a mean or latency percentile."""
    data = np.asarray(values, dtype=float)
    if not data.size:
        raise ValueError("Cannot resample an empty split")
    if data.min() == data.max():
        return float(data[0]), float(data[0])
    rng = np.random.default_rng(SEED)
    samples = rng.choice(data, size=(BOOTSTRAP_SAMPLES, len(data)))
    if percentile is None:
        stats = samples.mean(axis=1)
    else:
        stats = np.percentile(samples, percentile, axis=1)
    low, high = np.percentile(stats, [2.5, 97.5])
    return float(low), float(high)


def mcnemar(control: Sequence[float], treatment: Sequence[float]) -> dict:
    """Exact two-sided binomial test on discordant pairs in matching item order."""
    if not control or len(control) != len(treatment):
        raise ValueError("Expected nonempty paired outcomes")
    wins = sum(b > a for a, b in zip(control, treatment, strict=True))
    losses = sum(a > b for a, b in zip(control, treatment, strict=True))
    n = wins + losses
    tail = sum(comb(n, i) for i in range(min(wins, losses) + 1))
    deltas = [b - a for a, b in zip(control, treatment, strict=True)]
    return {
        "count": len(control),
        "wins": wins,
        "losses": losses,
        "delta": (wins - losses) / len(control),
        "ci95": bootstrap_ci(deltas),
        "p": min(1.0, 2 * tail / 2**n),
    }
