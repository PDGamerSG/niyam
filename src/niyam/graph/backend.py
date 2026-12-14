"""Read access to the regulation graph.

The retriever, the API and the tests talk to this small interface. `HydraBackend`
(in `niyam.graph.hydra`) answers it from HydraDB; `MemoryBackend` answers it from
a list of edges and is used in unit tests.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Protocol, runtime_checkable

from niyam.types import PathStep

DEFAULT_RELATIONS: tuple[str, ...] = ("REFERS_TO",)


@runtime_checkable
class GraphBackend(Protocol):
    def out_edges(
        self, pids: Sequence[str], relations: Sequence[str] = DEFAULT_RELATIONS
    ) -> list[PathStep]:
        """Edges that start at any of `pids`: what these passages cite."""
        ...

    def in_edges(
        self, pids: Sequence[str], relations: Sequence[str] = DEFAULT_RELATIONS
    ) -> list[PathStep]:
        """Edges that end at any of `pids`: what cites these passages."""
        ...


class MemoryBackend:
    """The same interface over an in-memory edge list."""

    def __init__(self, edges: Iterable[PathStep]):
        self._out: dict[str, list[PathStep]] = defaultdict(list)
        self._in: dict[str, list[PathStep]] = defaultdict(list)
        for edge in edges:
            self._out[edge.from_pid].append(edge)
            self._in[edge.to_pid].append(edge)

    def out_edges(
        self, pids: Sequence[str], relations: Sequence[str] = DEFAULT_RELATIONS
    ) -> list[PathStep]:
        return [e for pid in pids for e in self._out.get(pid, []) if e.relation in relations]

    def in_edges(
        self, pids: Sequence[str], relations: Sequence[str] = DEFAULT_RELATIONS
    ) -> list[PathStep]:
        return [e for pid in pids for e in self._in.get(pid, []) if e.relation in relations]
