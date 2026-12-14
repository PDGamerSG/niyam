"""Shared helpers for the trust tests: a small regulation graph on embedded Kuzu."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import PASSAGES

from niyam.graph.schema import extract
from niyam.trust.service import open_graph
from niyam.types import Passage, Usage

CORPUS = [Passage(**row) for row in PASSAGES]


def make_graph(folder: Path, passages: list[Passage] = CORPUS):
    """The regulation graph of `passages`, as the build writes it."""
    graph = open_graph(local=folder / "graph.kuzu")
    facts = extract(passages)
    graph.insert.facts({"entities": facts.entities})
    graph.insert.facts({"relations": facts.relations})
    return graph


REFUND_REPLY = {
    "obligations": [
        {
            "actor": "the Payment Service Provider",
            "modality": "must",
            "action": "refund the amount",
            "condition": "where an executed Payment Transaction was not authorised",
            "deadline": "",
            "quote": "the Payment Service Provider must refund the amount",
        }
    ]
}


class FakeLLM:
    def __init__(self):
        self.calls = 0

    def complete(self, system, user, model, max_tokens=1024, effort=None, use_cache=True):
        self.calls += 1
        if "must refund" in user:
            return (json.dumps(REFUND_REPLY), Usage())
        return ('{"obligations": []}', Usage())
