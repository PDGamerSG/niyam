"""Fit the two scorers of the adaptive graph retriever on dev data only.

Reads the dev splits of ObliQA-XRef, ObliQA and ObliQA-MP (never a test split),
computes the retriever's own inputs for every seed and walk candidate, fits two
logistic models with numpy, reports five-fold cross-validated dev results for a
small grid of settings, and writes src/niyam/graph/adaptive_weights.json.

    uv run python scripts/train_adaptive.py                  # read edges from HydraDB
    uv run python scripts/train_adaptive.py --edges e.jsonl  # or from a saved edge list
    uv run python scripts/train_adaptive.py --vector         # only fit hybrid_vec

Reading HydraDB is read-only. Each dataset gets the same total weight, so the
large ObliQA dev split does not drown out the other two.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np

from niyam.config import get_settings
from niyam.data import load_corpus
from niyam.data.loaders import DATASETS, load_general_items
from niyam.eval.metrics import general_metrics
from niyam.graph.adaptive import (
    SEED_FEATURES,
    VEC_SEED_FEATURES,
    VEC_WALK_FEATURES,
    WALK_FEATURES,
    WEIGHTS_FILE,
    AdaptiveGraphRetriever,
    Scorer,
    Settings,
    select,
)
from niyam.retrieve.bm25 import BM25Retriever

FOLDS = 5
L2 = 1.0
CHOSEN = Settings(protect=3, pool=10, walk_from=20, max_walked=5)
GRID = [(p, w) for p in (1, 3) for w in (3, 4, 5, 6, 8)]


def fit(x: np.ndarray, y: np.ndarray, w: np.ndarray, l2: float = L2) -> np.ndarray:
    """Weighted L2-regularised logistic regression by Newton steps. Last value is the bias."""
    x = np.hstack([x, np.ones((len(x), 1))])
    beta = np.zeros(x.shape[1])
    penalty = np.r_[np.full(x.shape[1] - 1, l2), 0.0]
    for _ in range(100):
        p = 1 / (1 + np.exp(-(x @ beta)))
        grad = x.T @ (w * (p - y)) + penalty * beta
        hess = (x * (w * p * (1 - p))[:, None]).T @ x + np.diag(penalty)
        step = np.linalg.solve(hess, grad)
        beta -= step
        if np.abs(step).max() < 1e-9:
            break
    return beta


def scorer(beta: np.ndarray, names: tuple[str, ...]) -> Scorer:
    return Scorer({n: float(b) for n, b in zip(names, beta[:-1], strict=True)}, float(beta[-1]))


def rows(plans, folds, names, kind):
    """One row per seed or walk candidate. Each dataset gets the same total weight."""
    x, y, w, fold = [], [], [], []
    for (dataset, gold, plan), f in zip(plans, folds, strict=True):
        for item in plan.seeds if kind == "seed" else plan.candidates:
            x.append([item.features[n] for n in names])
            y.append(float(item.pid in gold))
            w.append(1000 / COUNTS[dataset])
            fold.append(f)
    return np.array(x), np.array(y), np.array(w), np.array(fold)


def evaluate(plans, seed_by_fold, walk_by_fold, folds, settings, k=10):
    scores = {name: [] for name in DATASETS}
    for (dataset, gold, plan), f in zip(plans, folds, strict=True):
        chosen, _ = select(plan, seed_by_fold[f], walk_by_fold[f], settings, k)
        scores[dataset].append(general_metrics(gold, [pid for pid, _, _ in chosen], k))
    return {
        name: {m: float(np.mean([s[m] for s in values])) for m in values[0]}
        for name, values in scores.items()
        if values
    }


def baseline(plans, k=10):
    scores = {name: [] for name in DATASETS}
    for dataset, gold, plan in plans:
        scores[dataset].append(general_metrics(gold, [s.pid for s in plan.seeds][:k], k))
    return {n: {m: float(np.mean([s[m] for s in v])) for m in v[0]} for n, v in scores.items()}


COUNTS: dict[str, int] = {}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--edges", type=Path, help="JSON lines of citation edges")
    kinds = parser.add_mutually_exclusive_group()
    kinds.add_argument("--seeds", default="bm25,hybrid")
    kinds.add_argument(
        "--vector",
        dest="seeds",
        action="store_const",
        const="hybrid_vec",
        help="Fit only the hybrid walk with cosine similarity in both scorers.",
    )
    parser.add_argument("--output", type=Path, default=WEIGHTS_FILE)
    args = parser.parse_args()

    settings = get_settings()
    passages = load_corpus(settings.corpus_dir)
    if args.edges:
        from niyam.graph.backend import MemoryBackend
        from niyam.graph.citations import Edge

        lines = args.edges.read_text(encoding="utf-8").splitlines()
        backend = MemoryBackend(Edge.model_validate_json(line) for line in lines if line)
    else:
        from niyam.graph.hydra import open_backend

        backend = open_backend()
    items = []
    for dataset in DATASETS:
        mapped = load_general_items(settings.data_dir, dataset, "dev", passages).items
        COUNTS[dataset] = len(mapped)
        items += [(dataset, item) for item in mapped]
    folds = []
    seen = {}
    for dataset, _ in items:
        seen[dataset] = seen.get(dataset, -1) + 1
        folds.append(seen[dataset] % FOLDS)

    bm25 = BM25Retriever(passages)
    output = {
        "about": (
            "Coefficients of the adaptive graph retriever. Written by scripts/train_adaptive.py "
            "from the dev splits of ObliQA-XRef, ObliQA and ObliQA-MP. Do not edit by hand."
        ),
        "trained": date.today().isoformat(),
        "dev_questions": dict(COUNTS),
        "l2": L2,
        "settings": CHOSEN.__dict__,
        "features": {"seed": list(SEED_FEATURES), "walk": list(WALK_FEATURES)},
        "seeds": {},
    }
    if args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        output["seeds"] = previous.get("seeds", {})
    for kind in args.seeds.split(","):
        retriever_type = AdaptiveGraphRetriever
        seed_features, walk_features = SEED_FEATURES, WALK_FEATURES
        grid_settings = GRID
        if kind == "hybrid_vec":
            from niyam.graph.adaptive_vec import VectorAdaptiveGraphRetriever

            retriever_type = VectorAdaptiveGraphRetriever
            seed_features, walk_features = VEC_SEED_FEATURES, VEC_WALK_FEATURES
            grid_settings = [(CHOSEN.protect, CHOSEN.max_walked)]
        if kind == "bm25":
            seeds = bm25
        else:
            from niyam.retrieve.hybrid import build_hybrid_retriever

            seeds = build_hybrid_retriever(passages, bm25=bm25)
        dummy = Scorer({}, 0.0)
        retriever = retriever_type(
            seeds,
            backend,
            passages,
            seed_scorer=dummy,
            walk_scorer=dummy,
            settings=CHOSEN,
            keywords=bm25,
        )
        plans = [(d, set(item.gold_pids), retriever.plan(item.question)) for d, item in items]
        xs, ys, ws, fs = rows(plans, folds, seed_features, "seed")
        xw, yw, ww, fw = rows(plans, folds, walk_features, "walk")
        seed_cv, walk_cv = {}, {}
        for f in range(FOLDS):
            seed_cv[f] = scorer(fit(xs[fs != f], ys[fs != f], ws[fs != f]), seed_features)
            walk_cv[f] = scorer(fit(xw[fw != f], yw[fw != f], ww[fw != f]), walk_features)
        print(f"\n{kind} seeds: {len(ys)} seed rows, {len(yw)} walk rows, {int(yw.sum())} gold")
        base = baseline(plans)
        print(f"  {'search only':<22}", line(base))
        grid = {}
        for protect, max_walked in grid_settings:
            s = Settings(protect=protect, pool=10, walk_from=20, max_walked=max_walked)
            result = evaluate(plans, seed_cv, walk_cv, folds, s)
            grid[f"protect={protect},max_walked={max_walked}"] = result
            mark = " (chosen)" if s == CHOSEN else ""
            print(f"  protect {protect} max {max_walked}{mark:<9}", line(result))
        seed_all = scorer(fit(xs, ys, ws), seed_features)
        walk_all = scorer(fit(xw, yw, ww), walk_features)
        same = dict.fromkeys(range(FOLDS), seed_all), dict.fromkeys(range(FOLDS), walk_all)
        fitted = evaluate(plans, *same, folds, CHOSEN)
        print(f"  {'fitted on all dev':<22}", line(fitted))
        output["seeds"][kind] = {
            "seed": {"coef": seed_all.coef, "bias": seed_all.bias},
            "walk": {"coef": walk_all.coef, "bias": walk_all.bias},
            "dev_search_only": base,
            "dev_cross_validated": grid,
            "dev_fitted": fitted,
        }
        if kind == "hybrid_vec":
            output["seeds"][kind]["features"] = {"seed": seed_features, "walk": walk_features}
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {args.output}")


def line(result: dict) -> str:
    return "  ".join(
        f"{name} all-gold {v['AllGold@10'] * 100:5.1f} recall {v['Recall@10'] * 100:5.1f}"
        for name, v in result.items()
    )


if __name__ == "__main__":
    main()
