"""Retrievers by name, so the evaluation can run any of them the same way."""

from __future__ import annotations

import importlib
from collections.abc import Callable

from niyam.types import Passage, Retriever

# name -> "module:factory". A factory takes the corpus passages and returns a Retriever.
RETRIEVERS: dict[str, str] = {
    "bm25": "niyam.retrieve.bm25:BM25Retriever",
    "vector": "niyam.retrieve.vector:build_vector_retriever",
    "hybrid": "niyam.retrieve.hybrid:build_hybrid_retriever",
    "graph": "niyam.graph.retriever:build_graph_retriever",
    "graph_hybrid": "niyam.graph.retriever:build_graph_hybrid_retriever",
    "graph_adaptive": "niyam.graph.adaptive:build_graph_adaptive_retriever",
    "graph_hybrid_adaptive": "niyam.graph.adaptive:build_graph_hybrid_adaptive_retriever",
    "graph_hybrid_adaptive_vec": "niyam.graph.adaptive_vec:build_retriever",
}


def build_retriever(name: str, passages: list[Passage]) -> Retriever:
    if name not in RETRIEVERS:
        raise KeyError(f"unknown retriever {name!r}; known: {sorted(RETRIEVERS)}")
    module_name, attribute = RETRIEVERS[name].split(":")
    factory: Callable[[list[Passage]], Retriever] = getattr(
        importlib.import_module(module_name), attribute
    )
    return factory(passages)
