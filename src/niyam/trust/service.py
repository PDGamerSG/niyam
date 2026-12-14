"""The regulation graph and the LLM client that the trust routes and CLI share.

Both are opened on first use. The graph is a `SyncSelfGraph` over the regulation
namespace. It uses the HydraDB node from the settings, or an embedded Kuzu graph
when `NIYAM_TRUST_STORE` (or the CLI's `--local`) names a folder. Tests pass ready
objects to `TrustService` and override `get_trust` in the API.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

from niyam.config import Settings, get_settings

STORE_ENV = "NIYAM_TRUST_STORE"
# How long the list of uncertain citation edges is reused before it is read again.
QUEUE_TTL_S = 300.0


def open_graph(settings: Settings | None = None, local: str | Path | None = None) -> Any:
    """A `SyncSelfGraph` over the regulation namespace, with the build's schema."""
    from selfgraph import SyncSelfGraph

    from niyam.graph.schema import NAMESPACE, SCHEMA

    target = str(local or os.environ.get(STORE_ENV, "")).strip()
    if target and target.lower() != "hydradb":
        from selfgraph import KuzuStore

        Path(target).parent.mkdir(parents=True, exist_ok=True)
        store = KuzuStore(target)
    else:
        from niyam.temporal.stores import hydradb_store

        store = hydradb_store(settings)
    return SyncSelfGraph(
        store, namespace=NAMESPACE, schema=SCHEMA, schema_mode="strict", resolver="exact"
    )


class TrustService:
    """Lazily opened graph and LLM client, with one lock around graph calls."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        graph: Any | None = None,
        llm: Any | None = None,
        local: str | Path | None = None,
    ):
        self.settings = settings or get_settings()
        self._graph = graph
        self._llm = llm
        self._local = local
        self.lock = threading.RLock()
        self._queue: tuple[float, list[Any]] | None = None

    def graph(self) -> Any:
        with self.lock:
            if self._graph is None:
                self._graph = open_graph(self.settings, self._local)
            return self._graph

    def llm(self) -> Any:
        with self.lock:
            if self._llm is None:
                from niyam.answer.llm import LLMClient

                self._llm = LLMClient(self.settings)
            return self._llm

    def cached_candidates(self) -> list[Any] | None:
        if self._queue and time.monotonic() - self._queue[0] < QUEUE_TTL_S:
            return self._queue[1]
        return None

    def cache_candidates(self, items: list[Any]) -> None:
        self._queue = (time.monotonic(), items)

    def forget_candidates(self) -> None:
        self._queue = None

    def close(self) -> None:
        with self.lock:
            if self._graph is not None and hasattr(self._graph, "close"):
                self._graph.close()
            self._graph = None


_service: TrustService | None = None
_service_lock = threading.Lock()


def get_trust() -> TrustService:
    """The process-wide `TrustService`. Override this dependency in tests."""
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                _service = TrustService()
    return _service


def reset_trust() -> None:
    global _service
    with _service_lock:
        if _service is not None:
            _service.close()
        _service = None
