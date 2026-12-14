"""Shared helpers for the trust tests: a small regulation graph on embedded Kuzu."""

from __future__ import annotations

from pathlib import Path

from conftest import PASSAGES

from niyam.graph.schema import extract
from niyam.trust.service import open_graph
from niyam.types import Passage

CORPUS = [Passage(**row) for row in PASSAGES]


def make_graph(folder: Path, passages: list[Passage] = CORPUS):
    """The regulation graph of `passages`, as the build writes it."""
    graph = open_graph(local=folder / "graph.kuzu")
    facts = extract(passages)
    graph.insert.facts({"entities": facts.entities})
    graph.insert.facts({"relations": facts.relations})
    return graph
