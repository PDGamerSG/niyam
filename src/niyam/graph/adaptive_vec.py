"""Hybrid seeds and a citation walk with cosine similarity in both scorers."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from niyam.graph.adaptive import AdaptiveGraphRetriever, Plan, load_weights
from niyam.retrieve.hybrid import HybridRetriever, build_hybrid_retriever
from niyam.retrieve.vector import _normalize
from niyam.types import Passage, Retrieval, RetrievedPassage


@dataclass
class _DenseRanking:
    """Give hybrid search its usual dense ranks while keeping all scores for the walk."""

    passages: list[Passage]
    scores: np.ndarray
    name = "vector"

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        indices = np.argsort(-self.scores, kind="stable")[: max(k, 0)]
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=[
                RetrievedPassage(passage=self.passages[i], score=float(self.scores[i]), rank=rank)
                for rank, i in enumerate(indices, 1)
            ],
        )


class VectorAdaptiveGraphRetriever(AdaptiveGraphRetriever):
    name = "graph_hybrid_adaptive_vec"
    seed: HybridRetriever

    def plan(self, question: str, k: int = 10) -> Plan:
        # Use the same prefix, encoder and unit-length passage vectors as vector search.
        # Keep the scores local to this request, including passages outside the fusion pool.
        vector = self.seed.vector
        query = next(iter(vector._encoder.query_embed(vector._prefix + question)))
        scores = vector._matrix @ _normalize(query)
        dense = _DenseRanking(vector._passages, scores)
        hybrid = HybridRetriever(self.seed.bm25, dense)
        depth = max(k, self.settings.pool, self.settings.walk_from)
        hits = hybrid.retrieve(question, depth).passages
        plan = self._plan_from_hits(Plan(question=question), hits)
        peak = float(scores.max())
        for item in [*plan.seeds, *plan.candidates]:
            item.features["vector"] = (
                float(scores[self.order[item.pid]]) / peak if peak > 0 else 0.0
            )
        return plan


def build_retriever(passages: list[Passage]) -> VectorAdaptiveGraphRetriever:
    from niyam.graph.hydra import open_backend

    seed, walk, settings = load_weights("hybrid_vec")
    hybrid = build_hybrid_retriever(passages)
    return VectorAdaptiveGraphRetriever(
        hybrid,
        open_backend(),
        passages,
        seed_scorer=seed,
        walk_scorer=walk,
        settings=settings,
        keywords=hybrid.bm25,
    )
