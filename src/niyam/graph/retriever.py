"""Rank passages by seed relevance and evidence from a citation walk."""

from __future__ import annotations

import time

from niyam.graph.backend import GraphBackend
from niyam.graph.hydra import open_backend
from niyam.retrieve.bm25 import BM25Retriever
from niyam.types import Passage, PathStep, Retrieval, RetrievedPassage, Retriever


class GraphRetriever:
    name = "graph"

    def __init__(
        self,
        seed_retriever: Retriever,
        backend: GraphBackend,
        passages: list[Passage],
        *,
        n: int = 20,
        m: int = 3,
        hops: int = 1,
        reverse_weight: float = 0.95,
        keyword_weight: float = 0.5,
        seed_weight: float = 0.4,
        rank_decay: float = 0.2,
    ):
        if hops not in (1, 2) or n < 1 or m < 0:
            raise ValueError("Use one or two hops, positive n and nonnegative m")
        self.seed = seed_retriever
        self.backend = backend
        self.passages = {p.pid: p for p in passages}
        self.n, self.m, self.hops = n, m, hops
        self.reverse_weight = reverse_weight
        self.keyword_weight = keyword_weight
        self.seed_weight = seed_weight
        self.rank_decay = rank_decay
        self.keywords = None if isinstance(self.seed, BM25Retriever) else BM25Retriever(passages)

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        start = time.perf_counter()
        if k <= 0:
            return Retrieval(question=question, retriever=self.name, passages=[])
        # Reuse a single BM25 query for seed selection and neighbor scoring.
        size = max(self.n, k, 300 if self.keywords is None else 0)
        hits = self.seed.retrieve(question, size).passages
        seeds = {hit.passage.pid: hit.score for hit in hits}
        lexical = (
            seeds
            if self.keywords is None
            else {p.pid: score for p, score in self.keywords.search(question, 300)}
        )
        norm = max(lexical.values(), default=0) or 1
        peak = max(seeds.values(), default=0) or 1
        weights = {
            pid: seeds[pid] / peak / rank**self.rank_decay
            for rank, pid in enumerate(list(seeds)[: max(k, self.n)], 1)
        }
        keep = list(weights)[: min(k, self.m, self.n)]
        scores = {
            pid: weights[pid] * (1 if pid in keep else self.seed_weight)
            for pid in list(weights)[:k]
        }
        paths: dict[str, list[PathStep]] = {}
        frontier = {pid: (weights[pid], []) for pid in list(weights)[: self.n]}
        for _ in range(self.hops):
            if not frontier or len(keep) >= k:
                break
            next_frontier = {}
            pids = list(frontier)
            for reverse, fetch in [(False, self.backend.out_edges), (True, self.backend.in_edges)]:
                for step in fetch(pids):
                    source, target = step.from_pid, step.to_pid
                    if reverse:
                        source, target = target, source
                    if target not in self.passages or target in keep or source == target:
                        continue
                    weight, path = frontier[source]
                    if any(target in (e.from_pid, e.to_pid) for e in path):
                        continue
                    relevance = lexical.get(target, 0) / norm
                    score = weight * getattr(step, "confidence", 1.0)
                    score *= 1 - self.keyword_weight + self.keyword_weight * relevance
                    if reverse:
                        score *= self.reverse_weight
                    if score > scores.get(target, 0):
                        scores[target] = score
                        paths[target] = [*path, step]
                        if target not in frontier:
                            next_frontier[target] = (score * 0.7, paths[target])
            frontier = next_frontier

        ranked = keep + sorted(scores.keys() - set(keep), key=lambda pid: (-scores[pid], pid))
        passages = [
            RetrievedPassage(
                passage=self.passages[pid],
                score=scores[pid],
                rank=i,
                origin=paths[pid][-1].relation if pid in paths else "seed",
                path=paths.get(pid, []),
            )
            for i, pid in enumerate(ranked[:k], 1)
        ]
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=passages,
            latency_ms=(time.perf_counter() - start) * 1000,
        )


def build_graph_retriever(passages: list[Passage]) -> GraphRetriever:
    return GraphRetriever(BM25Retriever(passages), open_backend(), passages)


def build_graph_hybrid_retriever(passages: list[Passage]) -> GraphRetriever:
    try:
        from niyam.retrieve.hybrid import build_hybrid_retriever
    except ImportError as exc:
        raise RuntimeError(
            "graph_hybrid requires niyam.retrieve.hybrid.build_hybrid_retriever"
        ) from exc
    retriever = GraphRetriever(build_hybrid_retriever(passages), open_backend(), passages)
    retriever.name = "graph_hybrid"
    return retriever
