"""A citation walk that adds a walked passage only when it is likely to be relevant.

The plain graph retriever (`niyam.graph.retriever`) lets walked passages take
most of the top ten. That wins on citation-dependent questions and loses on
general ones, because good keyword matches are pushed out. This retriever keeps
the search results unless the walk finds something more likely to be relevant.

For one question:

1. Search returns the seeds. The first `protect` seeds always stay.
2. One batched read per direction gets the citation edges of the first
   `walk_from` seeds. Every passage linked to a seed is a walk candidate.
3. Two small logistic scorers estimate the chance that a passage is relevant:
   one for the remaining seeds in the top `pool`, one for walk candidates.
   Their inputs are listed in `SEED_FEATURES` and `WALK_FEATURES`.
4. The remaining places go to the passages with the highest chance, seeds and
   walk candidates alike. At most `max_walked` walk candidates are admitted.

`Retrieval.meta["walk"]` records every walk candidate with its chance, its
inputs and the reason it was or was not admitted. The coefficients are plain
data in `adaptive_weights.json`, written by `scripts/train_adaptive.py` from the
dev splits only.
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from niyam.graph.backend import GraphBackend
from niyam.retrieve.bm25 import BM25Retriever, tokenize
from niyam.types import Passage, PathStep, Retrieval, RetrievedPassage, Retriever

WEIGHTS_FILE = Path(__file__).with_name("adaptive_weights.json")

# What each scorer reads. Keyword scores are BM25 scores divided by the best
# BM25 score for the question, so 1.0 is the best keyword match in the corpus.
SEED_FEATURES = (
    "inv_rank",  # 1 / the seed's search rank
    "keyword",  # the seed's keyword score
    "linked",  # 1 / rank of a higher-ranked seed it cites or is cited by, else 0
)
WALK_FEATURES = (
    "keyword",  # the candidate's own keyword score
    "via_inv_rank",  # 1 / search rank of the seed that leads to it
    "via_keyword",  # keyword score of that seed
    "confidence",  # confidence of the citation edge, from the resolver
    "new_words",  # share of the question's word weight it adds beyond that seed
)
VEC_SEED_FEATURES = (*SEED_FEATURES, "vector")
VEC_WALK_FEATURES = (*WALK_FEATURES, "vector")


@dataclass(frozen=True)
class Scorer:
    """A logistic model: chance = 1 / (1 + exp(-(bias + sum(coef * feature))))."""

    coef: dict[str, float]
    bias: float

    def __call__(self, features: dict[str, float]) -> float:
        z = self.bias + sum(w * features[name] for name, w in self.coef.items())
        return 1 / (1 + math.exp(-max(-50.0, min(50.0, z))))


@dataclass
class Seed:
    pid: str
    rank: int
    features: dict[str, float]
    link: PathStep | None = None


@dataclass
class Candidate:
    pid: str
    via: str
    via_rank: int
    step: PathStep
    cites: bool  # True: the seed cites the candidate. False: the candidate cites the seed.
    features: dict[str, float]


@dataclass
class Plan:
    """Everything the selection step needs. Training reads the same object."""

    question: str
    seeds: list[Seed] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)


@dataclass(frozen=True)
class Settings:
    protect: int = 3
    pool: int = 10
    walk_from: int = 20
    max_walked: int = 5


def load_weights(kind: str, path: Path = WEIGHTS_FILE) -> tuple[Scorer, Scorer, Settings]:
    """Scorers and settings for `bm25` or `hybrid` seeds."""
    data = json.loads(path.read_text(encoding="utf-8"))
    part = data["seeds"][kind]
    seed = Scorer(dict(part["seed"]["coef"]), float(part["seed"]["bias"]))
    walk = Scorer(dict(part["walk"]["coef"]), float(part["walk"]["bias"]))
    if kind == "hybrid_vec":
        if set(seed.coef) != set(VEC_SEED_FEATURES) or set(walk.coef) != set(VEC_WALK_FEATURES):
            raise ValueError(f"{path} does not match the vector feature lists in {__name__}")
        return seed, walk, Settings(**data["settings"])
    if set(seed.coef) != set(SEED_FEATURES) or set(walk.coef) != set(WALK_FEATURES):
        raise ValueError(f"{path} does not match the feature lists in {__name__}")
    return seed, walk, Settings(**data["settings"])


class WordWeights:
    """Inverse document frequency per word, and the words of every passage."""

    def __init__(self, passages: list[Passage]):
        self.words = {p.pid: frozenset(tokenize(p.text)) for p in passages}
        counts = Counter(word for words in self.words.values() for word in words)
        n = len(passages)
        self.idf = {w: math.log((n - df + 0.5) / (df + 0.5) + 1) for w, df in counts.items()}

    def question(self, question: str) -> dict[str, float]:
        return {w: self.idf[w] for w in set(tokenize(question)) if self.idf.get(w, 0) > 0}

    def new_words(self, weights: dict[str, float], pid: str, over: str) -> float:
        total = sum(weights.values())
        if not total:
            return 0.0
        has, base = self.words[pid], self.words[over]
        return sum(w for word, w in weights.items() if word in has and word not in base) / total


class AdaptiveGraphRetriever:
    name = "graph_adaptive"

    def __init__(
        self,
        seed_retriever: Retriever,
        backend: GraphBackend,
        passages: list[Passage],
        *,
        seed_scorer: Scorer,
        walk_scorer: Scorer,
        settings: Settings | None = None,
        keywords: BM25Retriever | None = None,
    ):
        self.settings = settings or Settings()
        s = self.settings
        if not 0 <= s.protect <= s.pool or s.walk_from < 1 or s.max_walked < 0:
            raise ValueError("Use 0 <= protect <= pool, walk_from >= 1 and max_walked >= 0")
        self.seed = seed_retriever
        self.backend = backend
        self.passages = {p.pid: p for p in passages}
        self.order = {p.pid: i for i, p in enumerate(passages)}
        if keywords is None:
            keywords = seed_retriever if isinstance(seed_retriever, BM25Retriever) else None
        self.keywords = keywords or BM25Retriever(passages)
        self.words = WordWeights(passages)
        self.seed_scorer = seed_scorer
        self.walk_scorer = walk_scorer

    def _keyword_scores(self, question: str):
        tokens = tokenize(question)
        if not tokens:
            return None, 0.0
        # The full score vector gives a keyword score for any walked passage.
        scores = self.keywords._index.get_scores(tokens)
        return scores, float(scores.max()) if len(scores) else 0.0

    def plan(self, question: str, k: int = 10) -> Plan:
        """Seeds and walk candidates with the inputs of both scorers."""
        s = self.settings
        plan = Plan(question=question)
        hits = self.seed.retrieve(question, max(k, s.pool, s.walk_from)).passages
        return self._plan_from_hits(plan, hits)

    def _plan_from_hits(self, plan: Plan, hits: list[RetrievedPassage]) -> Plan:
        question, s = plan.question, self.settings
        ranked = list(dict.fromkeys(hit.passage.pid for hit in hits))
        if not ranked:
            return plan
        scores, peak = self._keyword_scores(question)

        def keyword(pid: str) -> float:
            return float(scores[self.order[pid]]) / peak if peak > 0 else 0.0

        rank = {pid: i for i, pid in enumerate(ranked[: s.walk_from], 1)}
        links: dict[str, tuple] = {}
        for cites, fetch in ((True, self.backend.out_edges), (False, self.backend.in_edges)):
            for step in fetch(list(rank)):
                seed, other = step.from_pid, step.to_pid
                if not cites:
                    seed, other = other, seed
                if seed not in rank or other not in self.passages or seed == other:
                    continue
                if other in rank and rank[other] <= rank[seed]:
                    continue  # a link counts only from a higher-ranked seed
                confidence = float(getattr(step, "confidence", 1.0))
                key = (rank[seed], -confidence, not cites)
                if other not in links or key < links[other][0]:
                    links[other] = (key, seed, step, cites, confidence)

        for i, pid in enumerate(ranked[: s.pool], 1):
            link = links.get(pid)
            plan.seeds.append(
                Seed(
                    pid=pid,
                    rank=i,
                    features={
                        "inv_rank": 1 / i,
                        "keyword": keyword(pid),
                        "linked": 1 / link[0][0] if link else 0.0,
                    },
                    link=link[2] if link else None,
                )
            )
        in_pool = set(ranked[: s.pool])
        weights = self.words.question(question)
        for pid, (key, seed, step, cites, confidence) in links.items():
            if pid in in_pool:
                continue
            plan.candidates.append(
                Candidate(
                    pid=pid,
                    via=seed,
                    via_rank=key[0],
                    step=step,
                    cites=cites,
                    features={
                        "keyword": keyword(pid),
                        "via_inv_rank": 1 / key[0],
                        "via_keyword": keyword(seed),
                        "confidence": confidence,
                        "new_words": self.words.new_words(weights, pid, seed),
                    },
                )
            )
        plan.candidates.sort(key=lambda c: (c.via_rank, c.pid))
        return plan

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        start = time.perf_counter()
        if k <= 0:
            return Retrieval(question=question, retriever=self.name, passages=[])
        plan = self.plan(question, k)
        chosen, meta = select(plan, self.seed_scorer, self.walk_scorer, self.settings, k)
        passages = []
        for i, (pid, chance, item) in enumerate(chosen, 1):
            walked = isinstance(item, Candidate)
            passages.append(
                RetrievedPassage(
                    passage=self.passages[pid],
                    score=chance,
                    rank=i,
                    origin=item.step.relation if walked else "seed",
                    path=[item.step] if walked else [],
                )
            )
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=passages,
            latency_ms=(time.perf_counter() - start) * 1000,
            meta=meta,
        )


def select(plan: Plan, seed_scorer: Scorer, walk_scorer: Scorer, settings: Settings, k: int):
    """Choose the top k. Returns [(pid, chance, Seed | Candidate)] and the explanation."""
    protect = min(settings.protect, k)
    kept = [(seed.pid, seed_scorer(seed.features), seed) for seed in plan.seeds[:protect]]
    pool = [(seed.pid, seed_scorer(seed.features), seed) for seed in plan.seeds[protect:]]
    walk = [(c.pid, walk_scorer(c.features), c) for c in plan.candidates]
    contest = sorted(pool + walk, key=lambda x: (-x[1], isinstance(x[2], Candidate), x[0]))
    chosen, verdicts, walked = list(kept), {}, 0
    for pid, chance, item in contest:
        if len(chosen) >= k:
            break
        if isinstance(item, Candidate):
            if walked >= settings.max_walked:
                verdicts[pid] = f"not added: the walk may add at most {settings.max_walked}"
                continue
            walked += 1
        chosen.append((pid, chance, item))

    taken = {pid for pid, _, _ in chosen}
    left_seeds = [x for x in pool if x[0] not in taken]
    weakest = min(chosen[protect:], key=lambda x: x[1], default=None)
    best_left = max(left_seeds, key=lambda x: x[1], default=None)
    rows = []
    for pid, chance, cand in walk:
        if pid in taken:
            if best_left:
                reason = (
                    f"added: chance {chance:.3f} beats search result #{best_left[2].rank} "
                    f"({best_left[1]:.3f}), the best one left out"
                )
            else:
                reason = f"added: chance {chance:.3f}, a free place in the top {k}"
        elif pid in verdicts:
            reason = verdicts[pid]
        elif weakest is not None:
            label = (
                f"search result #{weakest[2].rank}"
                if isinstance(weakest[2], Seed)
                else "a walked passage"
            )
            reason = (
                f"not added: chance {chance:.3f} is below {weakest[1]:.3f}, "
                f"the weakest kept ({label})"
            )
        else:
            reason = f"not added: the top {k} is filled by protected search results"
        rows.append(
            {
                "pid": pid,
                "admitted": pid in taken,
                "reason": reason,
                "chance": round(chance, 4),
                "via": cand.via,
                "via_rank": cand.via_rank,
                "direction": "cited by the seed" if cand.cites else "cites the seed",
                "citation": getattr(cand.step, "citation", "") or cand.step.evidence,
                "features": {name: round(v, 4) for name, v in cand.features.items()},
            }
        )
    rows.sort(key=lambda r: (not r["admitted"], -r["chance"], r["pid"]))
    meta = {
        "method": "adaptive walk",
        "protected": protect,
        "max_walked": settings.max_walked,
        "walk": rows,
        "replaced_seeds": [
            {"pid": pid, "rank": seed.rank, "chance": round(chance, 4)}
            for pid, chance, seed in left_seeds
        ],
    }
    protected_part, rest = chosen[:protect], chosen[protect:]
    rest.sort(key=lambda x: (-x[1], x[0]))
    return protected_part + rest, meta


def build_graph_adaptive_retriever(passages: list[Passage]) -> AdaptiveGraphRetriever:
    from niyam.graph.hydra import open_backend

    seed, walk, settings = load_weights("bm25")
    return AdaptiveGraphRetriever(
        BM25Retriever(passages),
        open_backend(),
        passages,
        seed_scorer=seed,
        walk_scorer=walk,
        settings=settings,
    )


def build_graph_hybrid_adaptive_retriever(passages: list[Passage]) -> AdaptiveGraphRetriever:
    from niyam.graph.hydra import open_backend
    from niyam.retrieve.hybrid import build_hybrid_retriever

    seed, walk, settings = load_weights("hybrid")
    hybrid = build_hybrid_retriever(passages)
    bm25 = hybrid.bm25 if isinstance(hybrid.bm25, BM25Retriever) else None
    retriever = AdaptiveGraphRetriever(
        hybrid,
        open_backend(),
        passages,
        seed_scorer=seed,
        walk_scorer=walk,
        settings=settings,
        keywords=bm25,
    )
    retriever.name = "graph_hybrid_adaptive"
    return retriever
