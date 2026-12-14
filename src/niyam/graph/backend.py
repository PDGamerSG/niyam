"""Read access to the regulation graph.

The retriever, the API and the tests talk to this small interface. `HydraBackend`
(in `niyam.graph.hydra`) answers it from HydraDB; `MemoryBackend` answers it from
a list of edges and is used in unit tests.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from niyam.types import PathStep

DEFAULT_RELATIONS: tuple[str, ...] = ("REFERS_TO",)


class Dependent(BaseModel):
    pid: str
    hops: int
    path: list[PathStep]


@dataclass
class ReadStamp:
    bookmark: str | None = None
    consistency: str | None = None


# Retrievers and API routes can use different drivers in the same request.
active_read: ContextVar[ReadStamp | None] = ContextVar("active_read", default=None)


@contextmanager
def capture_reads():
    stamp = ReadStamp()
    token = active_read.set(stamp)
    try:
        yield stamp
    finally:
        active_read.reset(token)


def check_bounds(max_hops: int, limit: int):
    if not 1 <= max_hops <= 4 or not 1 <= limit <= 10:
        raise ValueError("Use 1 to 4 hops and 1 to 10 paths")


def dependent_rules(paths: Iterable[list[PathStep]]) -> list[Dependent]:
    shortest = {}
    for path in sorted(paths, key=len):
        pid = path[0].from_pid
        shortest.setdefault(pid, Dependent(pid=pid, hops=len(path), path=path))
    return sorted(shortest.values(), key=lambda item: (item.hops, item.pid))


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

    def citation_paths(
        self, from_pid: str, to_pid: str, max_hops: int = 4, limit: int = 3
    ) -> list[list[PathStep]]: ...

    def connections(self, pids: Sequence[str]) -> list[list[PathStep]]: ...

    def dependents(self, pid: str, hops: int = 3) -> list[Dependent]: ...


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

    def citation_paths(self, from_pid: str, to_pid: str, max_hops: int = 4, limit: int = 3):
        check_bounds(max_hops, limit)
        queue = deque([(from_pid, [])])
        found = []
        while queue:
            pid, path = queue.popleft()
            if len(path) >= max_hops:
                continue
            for edge in self.out_edges([pid]):
                if edge.to_pid == pid or any(e.from_pid == edge.to_pid for e in path):
                    continue
                if edge.to_pid == to_pid:
                    found.append([*path, edge])
                    if len(found) == limit:
                        return found
                else:
                    queue.append((edge.to_pid, [*path, edge]))
        return found

    def connections(self, pids: Sequence[str]):
        unique = dict.fromkeys(pids)
        return [
            path
            for src in unique
            for dst in unique
            if src != dst
            for path in self.citation_paths(src, dst, max_hops=3, limit=1)
        ]

    def dependents(self, pid: str, hops: int = 3):
        if not 1 <= hops <= 3:
            raise ValueError("Use 1 to 3 hops")
        paths = {pid: []}
        frontier = [pid]
        for _ in range(hops):
            edges = self.in_edges(frontier)
            frontier = []
            for edge in edges:
                if edge.from_pid not in paths:
                    paths[edge.from_pid] = [edge, *paths[edge.to_pid]]
                    frontier.append(edge.from_pid)
        del paths[pid]
        return dependent_rules(paths.values())
