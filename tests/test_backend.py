from __future__ import annotations

from niyam.graph.backend import GraphBackend, MemoryBackend
from niyam.types import PathStep

EDGES = [
    PathStep(from_pid="a", relation="REFERS_TO", to_pid="b", evidence="Rule 1.2"),
    PathStep(from_pid="a", relation="PART_OF", to_pid="doc", evidence=""),
    PathStep(from_pid="c", relation="REFERS_TO", to_pid="b", evidence="Rule 1.2"),
]


def test_memory_backend_out_and_in_edges():
    backend = MemoryBackend(EDGES)
    assert isinstance(backend, GraphBackend)
    assert [e.to_pid for e in backend.out_edges(["a"])] == ["b"]
    assert sorted(e.from_pid for e in backend.in_edges(["b"])) == ["a", "c"]


def test_memory_backend_filters_relations():
    backend = MemoryBackend(EDGES)
    assert [e.to_pid for e in backend.out_edges(["a"], relations=("PART_OF",))] == ["doc"]
    assert backend.out_edges(["missing"]) == []
