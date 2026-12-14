"""`/ask` with a translated question: `graph_adaptive` is served with hybrid seeds.

The translator is a fake, so these tests need no key or network.
"""

from __future__ import annotations

import pytest
from conftest import PASSAGES
from fastapi.testclient import TestClient

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import MemoryBackend
from niyam.i18n import retrieval as translated
from niyam.retrieve.bm25 import BM25Retriever
from niyam.types import Answer, Passage, Retrieval, RetrievedPassage, Usage

CORPUS = [Passage(**row) for row in PASSAGES]
ENGLISH = "May the user still get redress after the deadline?"
HINDI = "क्या समय सीमा के बाद भी उपयोगकर्ता निवारण पा सकता है?"


class FakeTranslator:
    available = True

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def to_english(self, text, language="auto"):
        self.calls.append(("to_english", language))
        return ENGLISH, "hi"

    def from_english(self, text, language):
        self.calls.append(("from_english", language))
        return f"[{language}] {text}"


class RecordingRetriever:
    def __init__(self, name: str):
        self.name = name
        self.queries: list[str] = []

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        self.queries.append(question)
        hits = [RetrievedPassage(passage=CORPUS[0], score=1.0, rank=1)]
        return Retrieval(question=question, retriever=self.name, passages=hits)


class FakeAnswerer:
    def __init__(self):
        self.questions: list[str] = []

    def answer(self, question: str, retrieval: Retrieval) -> Answer:
        self.questions.append(question)
        return Answer(
            text="Yes [P1].", cited_pids=retrieval.pids[:1], model="fake", usage=Usage(calls=1)
        )


NAMES = ("graph", "graph_adaptive", "graph_hybrid_adaptive")


def _client(retrievers: dict) -> tuple[TestClient, FakeAnswerer, FakeTranslator]:
    answerer, translator = FakeAnswerer(), FakeTranslator()
    services = Services(
        Settings(),
        passages=CORPUS,
        retrievers={"bm25": BM25Retriever(CORPUS), **retrievers},
        backend=MemoryBackend([]),
        answerer=answerer,
        translator=translator,
    )
    app.dependency_overrides[get_services] = lambda: services
    return TestClient(app), answerer, translator


@pytest.fixture
def retrievers():
    yield {name: RecordingRetriever(name) for name in NAMES}
    app.dependency_overrides.clear()


def test_translated_question_uses_hybrid_seeds_for_the_adaptive_walk(retrievers):
    client, answerer, translator = _client(retrievers)
    body = {"question": HINDI, "language": "hi", "retriever": "graph_adaptive"}
    response = client.post("/ask", json=body)
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["retriever_used"] == "graph_hybrid_adaptive"
    assert retrievers["graph_hybrid_adaptive"].queries == [ENGLISH]
    assert retrievers["graph_adaptive"].queries == []
    assert answerer.questions == [ENGLISH]
    assert out["language"] == "hi" and out["answer"] == "[hi] Yes [P1]."
    assert out["degraded"] is False
    assert translator.calls == [("to_english", "hi"), ("from_english", "hi")]


@pytest.mark.parametrize("name", ["graph_adaptive", "graph"])
def test_english_question_keeps_the_requested_retriever(retrievers, monkeypatch, name):
    client, answerer, translator = _client(retrievers)

    def forbidden(*args, **kwargs):
        raise AssertionError("English questions must not reach the translated path")

    monkeypatch.setattr(translated, "translated_retriever", forbidden)
    response = client.post("/ask", json={"question": ENGLISH, "language": "en", "retriever": name})
    assert response.status_code == 200, response.text
    assert response.json()["retriever_used"] == name
    assert retrievers[name].queries == [ENGLISH]
    assert translator.calls == []


def test_translated_question_with_graph_is_unchanged(retrievers):
    client, _, _ = _client(retrievers)
    response = client.post("/ask", json={"question": HINDI, "language": "hi", "retriever": "graph"})
    assert response.status_code == 200, response.text
    assert response.json()["retriever_used"] == "graph"
    assert retrievers["graph"].queries == [ENGLISH]


def test_setting_off_keeps_keyword_seeds(retrievers, monkeypatch):
    monkeypatch.setenv("NIYAM_TRANSLATED_HYBRID_SEEDS", "0")
    client, _, _ = _client(retrievers)
    body = {"question": HINDI, "language": "hi", "retriever": "graph_adaptive"}
    response = client.post("/ask", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["retriever_used"] == "graph_adaptive"
    assert retrievers["graph_adaptive"].queries == [ENGLISH]


def test_missing_hybrid_retriever_falls_back_to_the_requested_one(retrievers, monkeypatch):
    del retrievers["graph_hybrid_adaptive"]
    client, _, _ = _client(retrievers)

    def no_build(self, name):
        raise RuntimeError("dense model files missing")

    monkeypatch.setattr(Services, "_build_retriever", no_build)
    body = {"question": HINDI, "language": "hi", "retriever": "graph_adaptive"}
    response = client.post("/ask", json=body)
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["retriever_used"] == "graph_adaptive"
    assert out["degraded"] is True
    assert "dense model files missing" in out["degraded_reasons"][0]
    assert retrievers["graph_adaptive"].queries == [ENGLISH]


def test_translated_retriever_map():
    assert translated.HYBRID_SEEDS == {"graph_adaptive": "graph_hybrid_adaptive"}
