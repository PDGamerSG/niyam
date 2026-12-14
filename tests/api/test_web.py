"""Routes the web app uses: passage search, the /api prefix and answer tags."""

from __future__ import annotations

import pytest
from conftest import PASSAGES
from fastapi.testclient import TestClient

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings
from niyam.graph.backend import MemoryBackend
from niyam.retrieve.bm25 import BM25Retriever
from niyam.types import Answer, Passage, PathStep, Retrieval, RetrievedPassage, Usage

CORPUS = [Passage(**row) for row in PASSAGES]
BY_PID = {p.pid: p for p in CORPUS}
EDGE = PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-tgt", evidence="Rules 19.17.2")


class Retriever:
    name = "graph"

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=[
                RetrievedPassage(passage=BY_PID["p-other"], score=3.0, rank=1),
                RetrievedPassage(passage=BY_PID["p-src"], score=2.0, rank=2),
                RetrievedPassage(
                    passage=BY_PID["p-tgt"], score=1.0, rank=3, origin="REFERS_TO", path=[EDGE]
                ),
            ][:k],
        )


class Answerer:
    def answer(self, question: str, retrieval: Retrieval) -> Answer:
        return Answer(
            text="Yes [P3], subject to the refund rule [P2].",
            cited_pids=["p-tgt", "p-src"],
            usage=Usage(calls=1),
        )


@pytest.fixture
def client():
    services = Services(
        Settings(),
        passages=CORPUS,
        retrievers={"graph": Retriever(), "bm25": BM25Retriever(CORPUS)},
        backend=MemoryBackend([EDGE]),
        answerer=Answerer(),
    )
    app.dependency_overrides[get_services] = lambda: services
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_search_by_rule_number(client):
    hits = client.get("/search", params={"q": "COBS 19.17.2"}).json()
    assert hits[0]["pid"] == "p-tgt"
    assert hits[0]["match"] == "number"
    assert hits[0]["document"] == "COBS"


def test_search_by_bare_number_and_clause(client):
    assert client.get("/search", params={"q": "19.19.1(1)"}).json()[0]["pid"] == "p-src"


def test_search_by_words(client):
    hits = client.get("/search", params={"q": "capital resources"}).json()
    assert hits[0]["pid"] == "p-other"
    assert hits[0]["match"] == "text"


def test_search_with_an_unknown_rulebook_falls_back_to_words(client):
    hits = client.get("/search", params={"q": "NOPE 19.17.2"}).json()
    assert all(h["match"] == "text" for h in hits)


def test_routes_answer_under_api_prefix(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/passages/p-tgt").json()["passage_id"] == "19.17.2"
    assert client.post("/api/ask", json={"question": "redress?"}).status_code == 200


def test_cited_passages_carry_their_answer_tag(client):
    body = client.post("/ask", json={"question": "redress?"}).json()
    tags = {c["pid"]: c["tag"] for c in body["cited"]}
    assert tags == {"p-tgt": 3, "p-src": 2}


# The /api prefix must not route around access control.


def test_api_prefix_write_needs_the_key(client, monkeypatch):
    monkeypatch.setenv("NIYAM_API_KEY", "secret-key")
    body = {"pid": "p-tgt", "text": "new", "effective_date": "2025-01-01", "source": "Circular"}
    assert client.post("/api/amendments", json=body).status_code == 401
    assert client.post("/amendments", json=body).status_code == 401
    keyed = client.post("/api/amendments", json=body, headers={"X-API-Key": "secret-key"})
    assert keyed.status_code != 401


def test_api_prefix_ask_is_rate_limited(client, monkeypatch):
    monkeypatch.setenv("NIYAM_ASK_PER_MINUTE", "1")
    codes = {client.post("/api/ask", json={"question": "redress?"}).status_code for _ in range(2)}
    assert 429 in codes
