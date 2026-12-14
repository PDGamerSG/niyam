"""Wiring for the API: heavy objects are built once, on first use.

`Services` holds the corpus, retrievers, graph backend, answerer, translator and rule
history. Each is built lazily by importing its package only when it is needed, so the
API starts even when `niyam.graph`, `niyam.answer` or HydraDB are missing; the routes
that need them answer 503 with the reason. Tests pass ready-made fakes to `Services`
and install it with `app.dependency_overrides[get_services]`.
"""

from __future__ import annotations

import importlib
import os
import threading
import time
from collections.abc import Callable
from typing import Any

from niyam.config import Settings, get_settings
from niyam.graph.backend import GraphBackend
from niyam.types import Answerer, Passage, Retriever

FALLBACK_RETRIEVER = "bm25"
# Retrievers that need the dense index, and the keyword-seeded one to use instead
# while it is not available.
VECTOR_RETRIEVERS = {
    "vector": "bm25",
    "hybrid": "bm25",
    "graph_hybrid": "graph",
    "graph_hybrid_adaptive": "graph_adaptive",
    "graph_hybrid_adaptive_vec": "graph_adaptive",
}


def _vector_on_demand() -> bool:
    """Build the dense index inside a request when it is missing (the default).

    A small hosted server sets NIYAM_VECTOR_ON_DEMAND=0 and builds the index in the
    background instead, so no request waits minutes for it.
    """
    return os.getenv("NIYAM_VECTOR_ON_DEMAND", "1") != "0"
# A failed build is not retried for this many seconds, so a down database does not
# slow every request down.
RETRY_AFTER_S = 30.0


class DependencyUnavailable(RuntimeError):
    """A component the request needs could not be built or reached."""

    def __init__(self, dependency: str, reason: str):
        super().__init__(f"{dependency} unavailable: {reason}")
        self.dependency = dependency
        self.reason = reason


def _describe(error: BaseException) -> str:
    if isinstance(error, ModuleNotFoundError):
        return f"module {error.name} is not installed"
    text = str(error).strip()
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


class _Lazy:
    """One object built on first use. A failure is remembered for RETRY_AFTER_S."""

    def __init__(self, name: str, build: Callable[[], Any]):
        self._name = name
        self._build = build
        self._value: Any = None
        self._built = False
        self._error: tuple[float, str] | None = None
        self._lock = threading.Lock()

    def get(self) -> Any:
        if self._built:
            return self._value
        with self._lock:
            if self._built:
                return self._value
            if self._error and time.monotonic() - self._error[0] < RETRY_AFTER_S:
                raise DependencyUnavailable(self._name, self._error[1])
            try:
                self._value = self._build()
            except DependencyUnavailable as error:
                self._error = (time.monotonic(), error.reason)
                raise
            except Exception as error:  # noqa: BLE001 - any build failure becomes a 503
                self._error = (time.monotonic(), _describe(error))
                raise DependencyUnavailable(self._name, self._error[1]) from error
            self._built = True
            return self._value

    def set(self, value: Any) -> None:
        self._value, self._built = value, True

    @property
    def built(self) -> bool:
        return self._built


class Services:
    """Everything the routes need. Pass objects to override the default builders."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        passages: list[Passage] | None = None,
        retrievers: dict[str, Retriever] | None = None,
        backend: GraphBackend | None = None,
        answerer: Answerer | None = None,
        translator: Any | None = None,
        history: Any | None = None,
    ):
        self.settings = settings or get_settings()
        self._corpus = _Lazy("corpus", self._load_corpus)
        self._backend = _Lazy("graph", self._open_backend)
        self._translator = _Lazy("translator", self._build_translator)
        self._history = _Lazy("rule history", self._open_history)
        self._answerers: dict[bool, _Lazy] = {
            flag: _Lazy("LLM", lambda flag=flag: self._build_answerer(flag))
            for flag in (False, True)
        }
        self._retrievers: dict[str, _Lazy] = {}
        self._retrievers_lock = threading.Lock()

        if passages is not None:
            self._corpus.set({p.pid: p for p in passages})
        if backend is not None:
            self._backend.set(backend)
        if answerer is not None:
            for lazy in self._answerers.values():
                lazy.set(answerer)
        if translator is not None:
            self._translator.set(translator)
        if history is not None:
            self._history.set(history)
        for name, retriever in (retrievers or {}).items():
            self._retriever_slot(name).set(retriever)

    # Accessors. Each raises DependencyUnavailable with the reason.

    def passages(self) -> dict[str, Passage]:
        return self._corpus.get()

    def passage(self, pid: str) -> Passage | None:
        return self.passages().get(pid)

    def retriever(self, name: str) -> Retriever:
        return self._retriever_slot(name).get()

    def backend(self) -> GraphBackend:
        return self._backend.get()

    def answerer(self, show_paths: bool = False) -> Answerer:
        return self._answerers[bool(show_paths)].get()

    def translator(self) -> Any:
        return self._translator.get()

    def history(self) -> Any:
        return self._history.get()

    def corpus_loaded(self) -> bool:
        return self._corpus.built

    def close(self) -> None:
        for lazy in (self._history, self._translator, self._backend):
            if lazy.built and hasattr(lazy.get(), "close"):
                lazy.get().close()

    # Default builders

    def _retriever_slot(self, name: str) -> _Lazy:
        with self._retrievers_lock:
            if name not in self._retrievers:
                self._retrievers[name] = _Lazy(
                    f"retriever {name}", lambda: self._build_retriever(name)
                )
            return self._retrievers[name]

    def _load_corpus(self) -> dict[str, Passage]:
        corpus_dir = self.settings.corpus_dir
        if not (corpus_dir / "passage_corpus.jsonl").exists():
            raise DependencyUnavailable(
                "corpus",
                f"{corpus_dir}/passage_corpus.jsonl not found; run `make data` or set "
                "NIYAM_DATA_DIR",
            )
        from niyam.data.loaders import load_corpus

        return {p.pid: p for p in load_corpus(corpus_dir)}

    def _build_retriever(self, name: str) -> Retriever:
        from niyam.retrieve.registry import build_retriever

        passages = list(self.passages().values())
        if name in VECTOR_RETRIEVERS and not _vector_on_demand():
            from niyam.retrieve.vector import index_ready

            if not index_ready(passages):
                raise DependencyUnavailable(
                    f"retriever {name}",
                    "the vector index is still being built on this server; try again later",
                )
        return build_retriever(name, passages)

    def _open_backend(self) -> GraphBackend:
        hydra = importlib.import_module("niyam.graph.hydra")
        return hydra.open_backend(settings=self.settings)

    def _build_answerer(self, show_paths: bool) -> Answerer:
        answer = importlib.import_module("niyam.answer")
        return answer.build_answerer(settings=self.settings, show_paths=show_paths)

    def _build_translator(self) -> Any:
        from niyam.i18n.sarvam import Translator

        return Translator(settings=self.settings)

    def _open_history(self) -> Any:
        from niyam.temporal.history import RuleHistory

        return RuleHistory.from_settings(self.settings, passages=self.passages())


_services: Services | None = None
_services_lock = threading.Lock()


def get_services() -> Services:
    """The process-wide `Services`. Override this dependency in tests."""
    global _services
    if _services is None:
        with _services_lock:
            if _services is None:
                _services = Services()
    return _services


def reset_services() -> None:
    global _services
    with _services_lock:
        if _services is not None:
            _services.close()
        _services = None
