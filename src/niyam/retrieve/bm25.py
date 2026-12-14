"""Keyword search over passages. Used as a baseline and as the graph's seed step."""

from __future__ import annotations

import re
import time

import bm25s

from niyam.types import Passage, Retrieval, RetrievedPassage

_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens. Rule numbers such as 19.17.2 stay in one piece."""
    return _TOKEN.findall(text.lower())


class BM25Retriever:
    name = "bm25"

    def __init__(self, passages: list[Passage]):
        self._passages = passages
        self._index = bm25s.BM25()
        self._index.index([tokenize(p.text) for p in passages], show_progress=False)

    def search(self, question: str, k: int = 10) -> list[tuple[Passage, float]]:
        tokens = tokenize(question)
        if not tokens:
            return []
        k = min(k, len(self._passages))
        ids, scores = self._index.retrieve([tokens], k=k, show_progress=False)
        return [
            (self._passages[int(i)], float(s))
            for i, s in zip(ids[0], scores[0], strict=True)
            if s > 0
        ]

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        start = time.perf_counter()
        hits = self.search(question, k)
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=[
                RetrievedPassage(passage=p, score=s, rank=rank)
                for rank, (p, s) in enumerate(hits, start=1)
            ],
            latency_ms=(time.perf_counter() - start) * 1000,
        )
