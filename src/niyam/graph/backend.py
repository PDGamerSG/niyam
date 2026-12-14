"""Read access to the regulation graph.

The retriever, the API and the tests talk to this small interface. `HydraBackend`
(in `niyam.graph.hydra`) answers it from HydraDB; `MemoryBackend` answers it from
a list of edges and is used in unit tests.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable
from uuid import uuid4

from pydantic import BaseModel

from niyam.types import PathStep

DEFAULT_RELATIONS: tuple[str, ...] = ("REFERS_TO",)


class Dependent(BaseModel):
    pid: str
    hops: int
    path: list[PathStep]


@dataclass
class GraphRead:
    """One finished HydraDB read: what it was for, how long it took, what it returned."""

    label: str
    kind: str
    ms: float
    rows: int
    consistency: str | None
    bookmark: str | None
    correlation_id: str


@dataclass
class ReadStamp:
    """The reads made inside one `capture_reads` block.

    `bookmark` and `consistency` describe the last read. `reads` keeps every read
    in order. Reads that fail are not recorded. When `correlation_id` is set, each
    Bolt read also carries it as transaction metadata.
    """

    bookmark: str | None = None
    consistency: str | None = None
    correlation_id: str | None = None
    reads: list[GraphRead] = field(default_factory=list)

    def record(
        self,
        *,
        label: str,
        kind: str,
        ms: float,
        rows: int,
        consistency: str | None,
        bookmark: str | None,
    ) -> None:
        self.bookmark = bookmark
        self.consistency = consistency
        self.reads.append(
            GraphRead(
                label=label,
                kind=kind,
                ms=round(ms, 3),
                rows=rows,
                consistency=consistency,
                bookmark=bookmark,
                correlation_id=self.correlation_id or "",
            )
        )


# Retrievers and API routes can use different drivers in the same request.
active_read: ContextVar[ReadStamp | None] = ContextVar("active_read", default=None)
# A caller can name the reads in a block when the backend method alone does not say
# what they are for, for example "links among cited rules" for `out_edges`.
read_label: ContextVar[str | None] = ContextVar("read_label", default=None)
# What the passages in a read are, in plain words, for the backend's own labels.
read_subject: ContextVar[str] = ContextVar("read_subject", default="the given rules")


@contextmanager
def capture_reads(correlation_id: str | None = None):
    """Record the reads made in this block.

    With a `correlation_id`, every Bolt read in the block is tagged with it. Pass the
    same id to two blocks to tag both with one request.
    """
    stamp = ReadStamp(correlation_id=correlation_id)
    token = active_read.set(stamp)
    try:
        yield stamp
    finally:
        active_read.reset(token)


@contextmanager
def label_reads(label: str | None = None, *, subject: str | None = None):
    """Name the reads in this block.

    `label` replaces the backend's own label. `subject` only says which passages
    the backend's label is about, for example "the search results".
    """
    tokens = []
    if label is not None:
        tokens.append((read_label, read_label.set(label)))
    if subject is not None:
        tokens.append((read_subject, read_subject.set(subject)))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


def new_correlation_id() -> str:
    return uuid4().hex


def step_slug(label: str) -> str:
    """A short ASCII form of a label for `hydradb.caller.step`."""
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:80] or "read"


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
