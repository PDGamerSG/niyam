"""Fuse BM25 and dense ranks without comparing their score scales."""

from __future__ import annotations

import time
from collections import defaultdict

from niyam.retrieve.registry import build_retriever
from niyam.types import Passage, Retrieval, RetrievedPassage, Retriever

RRF_CONSTANT = 60
CANDIDATE_DEPTH = 100


class HybridRetriever:
    name = "hybrid"

    def __init__(self, bm25: Retriever, vector: Retriever):
        self.bm25 = bm25
        self.vector = vector

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        start = time.perf_counter()
        scores: dict[str, float] = defaultdict(float)
        candidates: dict[str, Passage] = {}
        for retriever in (self.bm25, self.vector):
            result = retriever.retrieve(question, max(k, CANDIDATE_DEPTH))
            for rank, hit in enumerate(result.passages, 1):
                pid = hit.passage.pid
                candidates[pid] = hit.passage
                scores[pid] += 1 / (RRF_CONSTANT + rank)

        ranked = sorted(scores, key=lambda pid: (-scores[pid], pid))[: max(0, k)]
        hits = [
            RetrievedPassage(passage=candidates[pid], score=scores[pid], rank=rank)
            for rank, pid in enumerate(ranked, 1)
        ]
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=hits,
            latency_ms=(time.perf_counter() - start) * 1000,
        )


def build_hybrid_retriever(
    passages: list[Passage], bm25: Retriever | None = None, vector: Retriever | None = None
) -> HybridRetriever:
    return HybridRetriever(
        bm25 if bm25 is not None else build_retriever("bm25", passages),
        vector if vector is not None else build_retriever("vector", passages),
    )
