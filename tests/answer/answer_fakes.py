"""Offline stand-ins for the LLM, shared by the answer tests."""

from __future__ import annotations

import threading
from collections.abc import Callable

from niyam.answer.llm import Completion, RawResult
from niyam.types import Passage, PathStep, Retrieval, RetrievedPassage, Usage


class FakeClient:
    """Plays the role of LLMClient for the answerer and the judge."""

    def __init__(self, replies: list[str] | Callable[[str, str], str], cached: bool = False):
        self.replies = replies
        self.cached = cached
        self.calls: list[dict] = []

    def complete(self, system, user, model, max_tokens=1024, effort=None, use_cache=True):
        self.calls.append(
            {"system": system, "user": user, "model": model, "max_tokens": max_tokens}
        )
        if callable(self.replies):
            text = self.replies(system, user)
        else:
            text = self.replies[min(len(self.calls), len(self.replies)) - 1]
        usage = Usage(input_tokens=100, output_tokens=20, cost_usd=0.001, latency_ms=5, calls=1)
        return Completion(text, usage, cached=self.cached, backend="fake", model=model)


class FakeBackend:
    """Plays the role of a backend inside a real LLMClient."""

    name = "fake"

    def __init__(self, results: list[RawResult | Exception] | None = None, delay: float = 0.0):
        self.results = results or [RawResult("hello", 1000, 200)]
        self.delay = delay
        self.calls = 0
        self._lock = threading.Lock()

    def call(self, *, system, user, model, max_tokens, effort):
        with self._lock:
            self.calls += 1
            index = min(self.calls, len(self.results)) - 1
        if self.delay:
            threading.Event().wait(self.delay)
        result = self.results[index]
        if isinstance(result, Exception):
            raise result
        return result


def passage(pid: str, text: str, document_id: int = 3, passage_id: str = "1.1") -> Passage:
    return Passage(pid=pid, document_id=document_id, passage_id=passage_id, text=text)


def sample_retrieval() -> Retrieval:
    """A seed passage and the rule it cites, reached by a graph walk."""
    src = passage(
        "p-src",
        "Subject to Rule 19.17.1, the Payment Service Provider must refund the amount.",
        passage_id="19.19.1.(1)",
    )
    tgt = passage(
        "p-tgt", "A user must notify the provider within 13 months.", passage_id="19.17.1"
    )
    other = passage("p-other", "Capital must be adequate.", document_id=7, passage_id="2.1")
    step = PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-tgt", evidence="Rule 19.17.1")
    return Retrieval(
        question="Can the user claim a refund late?",
        retriever="graph",
        passages=[
            RetrievedPassage(passage=src, score=3.0, rank=1),
            RetrievedPassage(passage=tgt, score=2.0, rank=2, origin="REFERS_TO", path=[step]),
            RetrievedPassage(passage=other, score=1.0, rank=3),
        ],
    )
