"""Retrieval-only evaluation on ObliQA, ObliQA-MP and ObliQA-XRef.

All three datasets ask about the same 13,015 ADGM passages. ObliQA and ObliQA-MP
have a variable number of gold passages and no reference answers, so this run
scores retrieval only. ObliQA-XRef is included so the three test sets can be read
side by side with the same metric definitions.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter

import numpy as np

from niyam.config import get_settings
from niyam.data import load_corpus
from niyam.data.download import sha256_of
from niyam.data.loaders import DATASETS, GENERAL_FILES, load_general_items
from niyam.eval.metrics import BOOTSTRAP_SAMPLES, SEED, bootstrap_ci, general_metrics, mcnemar
from niyam.eval.runner import _evaluate, _resume
from niyam.eval.summary import _aggregate
from niyam.retrieve.hybrid import CANDIDATE_DEPTH, RRF_CONSTANT, HybridRetriever
from niyam.retrieve.registry import build_retriever
from niyam.types import RetrievalItem, Retriever

DEFAULT_RETRIEVERS = (
    "bm25",
    "vector",
    "hybrid",
    "graph",
    "graph_hybrid",
    "graph_adaptive",
    "graph_hybrid_adaptive",
    "graph_hybrid_adaptive_vec",
)
# (control, treatment) pairs compared question by question.
COMPARISONS = (
    ("bm25", "graph"),
    ("bm25", "graph_adaptive"),
    ("graph", "graph_adaptive"),
    ("hybrid", "graph_hybrid"),
    ("hybrid", "graph_hybrid_adaptive"),
    ("graph_hybrid", "graph_hybrid_adaptive"),
    ("hybrid", "graph_hybrid_adaptive_vec"),
    ("graph_hybrid_adaptive", "graph_hybrid_adaptive_vec"),
)
logger = logging.getLogger(__name__)


def split_file(dataset: str, split: str):
    settings = get_settings()
    if dataset == "obliqa-xref":
        return settings.data_dir / "adgm" / f"{split}.jsonl"
    return settings.data_dir / dataset / GENERAL_FILES[dataset][split]


def observations(item: RetrievalItem, record: dict, k: int) -> dict[str, float]:
    values = general_metrics(item.gold_pids, record["pids"], k)
    values["walked"] = float(sum(origin != "seed" for origin in record["origins"][:k]))
    values["retrieval_ms"] = record["retrieval"]["latency_ms"]
    return values


def summarize(items: list[RetrievalItem], runs: dict[str, dict], k: int) -> dict:
    pipelines, outcomes = {}, {}
    for name, records in runs.items():
        rows = [observations(item, records[item.item_id], k) for item in items]
        outcomes[name] = rows
        pipelines[name] = _aggregate(rows, intervals=True)
        sizes = [len(item.gold_pids) for item in items]
        pipelines[name]["by_gold_count"] = {
            str(n): _aggregate([r for size, r in zip(sizes, rows, strict=True) if size == n])
            for n in sorted(Counter(sizes))
        }
    comparisons = []
    for control, treatment in COMPARISONS:
        if control not in outcomes or treatment not in outcomes:
            continue
        a, b = outcomes[control], outcomes[treatment]
        test = mcnemar([r[f"AllGold@{k}"] for r in a], [r[f"AllGold@{k}"] for r in b])
        recall = [y[f"Recall@{k}"] - x[f"Recall@{k}"] for x, y in zip(a, b, strict=True)]
        comparisons.append(
            dict(
                control=control,
                treatment=treatment,
                metric=f"AllGold@{k}",
                recall_delta=float(np.mean(recall)),
                recall_ci95=bootstrap_ci(recall),
                **test,
            )
        )
    return {"pipelines": pipelines, "comparisons": comparisons}


def run(
    dataset: str,
    split: str = "dev",
    limit: int | None = None,
    tag: str | None = None,
    retrievers: tuple[str, ...] = DEFAULT_RETRIEVERS,
    strict: bool = False,
) -> dict:
    """Run or resume one dataset split and save `results/<tag>.json`."""
    if dataset not in DATASETS:
        raise ValueError(f"dataset must be one of {', '.join(DATASETS)}")
    settings = get_settings()
    tag = tag or f"general-{dataset}-{split}"
    for name in (tag, *retrievers):
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", name):
            raise ValueError(f"Invalid tag or retriever name: {name!r}")
    if settings.top_k < 1 or (limit is not None and limit < 1):
        raise ValueError("top_k and limit must be positive")
    passages = load_corpus(settings.corpus_dir)
    mapped = load_general_items(settings.data_dir, dataset, split, passages)
    items = mapped.items[:limit]
    if not items:
        raise ValueError(f"No questions in {dataset} {split}")
    config = {
        "dataset": dataset,
        "split": split,
        "corpus": settings.corpus,
        "k": settings.top_k,
        "corpus_sha256": sha256_of(settings.corpus_dir / "passage_corpus.jsonl"),
        "split_sha256": sha256_of(split_file(dataset, split)),
        "rrf_constant": RRF_CONSTANT,
        "candidate_depth": max(settings.top_k, CANDIDATE_DEPTH),
        "embed_model": settings.embed_model,
        "answer_model": None,
        "judge_model": None,
    }
    directory = settings.results_dir / "runs" / tag
    directory.mkdir(parents=True, exist_ok=True)
    runs, skipped, built = {}, [], {}
    # The hybrid factory builds both components through the registry. Reuse them.
    for name in sorted(dict.fromkeys(retrievers), key=lambda n: n != "hybrid"):
        path = directory / f"{name}.jsonl"
        records = _resume(path, config)
        pending = [item for item in items if item.item_id not in records]
        if pending:
            try:
                if name not in built:
                    built[name] = build_retriever(name, passages)
            except Exception as exc:
                if strict:
                    raise
                logger.warning("Skipping %s: %s", name, exc)
                skipped.append(name)
                continue
            retriever: Retriever = built[name]
            if isinstance(retriever, HybridRetriever):
                built.update(bm25=retriever.bm25, vector=retriever.vector)
            _evaluate(retriever, pending, None, records, path, config)
        runs[name] = records
    if not runs:
        raise RuntimeError("No retrievers available. Check the warnings or retry with --strict.")
    ordered = {name: runs[name] for name in retrievers if name in runs}
    summary = {
        **config,
        "tag": tag,
        "limit": limit,
        "count": len(items),
        "passages": len(passages),
        "mapping": mapped.counts(),
        "retrievers": list(retrievers),
        "skipped": skipped,
        "bootstrap_samples": BOOTSTRAP_SAMPLES,
        "seed": SEED,
        **summarize(items, ordered, settings.top_k),
    }
    output = settings.results_dir / f"{tag}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    tmp.replace(output)
    return summary
