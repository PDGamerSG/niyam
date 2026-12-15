"""HTTP API tests with FastAPI's TestClient and fakes. No database, network or key."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from conftest import PASSAGES
from fastapi.testclient import TestClient

from niyam.api.app import app
from niyam.api.deps import Services, get_services
from niyam.config import Settings, get_settings
from niyam.graph.backend import MemoryBackend
from niyam.i18n.sarvam import BASE_URL, Translator
from niyam.retrieve.bm25 import BM25Retriever
from niyam.temporal import RuleHistory
from niyam.types import Answer, Passage, PathStep, Retrieval, RetrievedPassage, Usage

CORPUS = [Passage(**row) for row in PASSAGES]
BY_PID = {p.pid: p for p in CORPUS}
EDGE = PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-tgt", evidence="Rules 19.17.2")
EDGES = [
    EDGE,
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-time", evidence="Rules 19.17.1"),
    PathStep(from_pid="p-tgt", relation="REFERS_TO", to_pid="p-time", evidence="Rule 19.17.1"),
]
QUESTION = "May the user still pursue redress after the time limit?"


class FakeGraphRetriever:
    name = "graph"

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=[
                RetrievedPassage(passage=BY_PID["p-src"], score=2.0, rank=1),
                RetrievedPassage(
                    passage=BY_PID["p-tgt"], score=1.0, rank=2, origin="REFERS_TO", path=[EDGE]
                ),
            ][:k],
        )


class BrokenRetriever:
    name = "graph"

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        raise ConnectionError("HydraDB refused the connection")


class FakeAnswerer:
    def __init__(self):
        self.questions: list[str] = []

    def answer(self, question: str, retrieval: Retrieval) -> Answer:
        self.questions.append(question)
        return Answer(
            text='Yes [P1]. Under Rule 19.17.2 the user "is entitled to redress".',
            cited_pids=retrieval.pids[:2],
            model="fake",
            usage=Usage(input_tokens=100, output_tokens=20, cost_usd=0.001, calls=1),
        )


class EnglishOnly:
    available = False

    def to_english(self, text, language="auto"):
        raise AssertionError("not called for English")


@pytest.fixture
def history():
    with RuleHistory.local(passages=CORPUS) as h:
        yield h


@pytest.fixture
def answerer():
    return FakeAnswerer()


def make_client(**overrides) -> TestClient:
    services = Services(Settings(), **overrides)
    app.dependency_overrides[get_services] = lambda: services
    return TestClient(app)


@pytest.fixture
def client(history, answerer):
    yield make_client(
        passages=CORPUS,
        retrievers={"graph": FakeGraphRetriever(), "bm25": BM25Retriever(CORPUS)},
        backend=MemoryBackend(EDGES),
        answerer=answerer,
        translator=Translator("", backoff=0),
        history=history,
    )
    app.dependency_overrides.clear()


# /ask


class SeedsOnlyRetriever:
    """Finds the citing and the cited passage by search, so neither has a walk path."""

    name = "graph"

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=[
                RetrievedPassage(passage=BY_PID["p-src"], score=2.0, rank=1),
                RetrievedPassage(passage=BY_PID["p-tgt"], score=1.0, rank=2),
            ],
        )


def test_ask_reports_the_answer_check(client):
    body = client.post("/ask", json={"question": QUESTION, "language": "en"}).json()
    check = body["citation_check"]
    assert set(check) >= {"ok", "unsupported_figures", "unknown_citations"}
    assert check["unknown_citations"] == []


class InventedFigureAnswerer:
    def answer(self, question: str, retrieval: Retrieval) -> Answer:
        return Answer(
            text="The user has 99 months to notify the provider [P1].",
            cited_pids=[retrieval.passages[0].passage.pid],
        )


def test_ask_flags_a_figure_no_cited_passage_holds(history):
    client = make_client(
        passages=CORPUS,
        retrievers={"graph": SeedsOnlyRetriever(), "bm25": BM25Retriever(CORPUS)},
        backend=MemoryBackend(EDGES),
        answerer=InventedFigureAnswerer(),
        translator=Translator("", backoff=0),
        history=history,
    )
    body = client.post("/ask", json={"question": QUESTION, "language": "en"}).json()
    app.dependency_overrides.clear()
    check = body["citation_check"]
    assert check["ok"] is False
    assert any("99" in f["figure"] for f in check["unsupported_figures"])


def test_ask_shows_citation_links_between_cited_passages(history, answerer):
    client = make_client(
        passages=CORPUS,
        retrievers={"graph": SeedsOnlyRetriever(), "bm25": BM25Retriever(CORPUS)},
        backend=MemoryBackend(EDGES),
        answerer=answerer,
        translator=Translator("", backoff=0),
        history=history,
    )
    body = client.post("/ask", json={"question": QUESTION, "language": "en"}).json()
    app.dependency_overrides.clear()
    assert [c["origin"] for c in body["cited"]] == ["seed", "seed"]
    assert body["paths"] == [EDGE.model_dump()]
    assert body["connections"] == [[EDGE.model_dump()]]


def test_ask_in_english_with_graph_paths(client):
    response = client.post("/ask", json={"question": QUESTION, "language": "en"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["language"] == "en"
    assert body["answer"] == body["answer_english"]
    assert body["retriever_used"] == "graph"
    assert body["degraded"] is False
    assert [c["pid"] for c in body["cited"]] == ["p-src", "p-tgt"]
    target = body["cited"][1]
    assert target["origin"] == "REFERS_TO"
    assert target["passage_id"] == "19.17.2"
    assert target["path"][0]["evidence"] == "Rules 19.17.2"
    assert "redress" in target["quote"]
    assert body["paths"] == [EDGE.model_dump()]
    assert body["connections"] == [[EDGE.model_dump()]]
    assert body["usage"]["input_tokens"] == 100
    assert body["latency_ms"] >= 0


def test_ask_auto_detects_english_without_a_key(client):
    response = client.post("/ask", json={"question": QUESTION})
    assert response.status_code == 200
    assert response.json()["language"] == "en"


def test_ask_falls_back_to_bm25_when_the_graph_is_down(answerer):
    client = make_client(
        passages=CORPUS,
        retrievers={"graph": BrokenRetriever(), "bm25": BM25Retriever(CORPUS)},
        answerer=answerer,
        translator=EnglishOnly(),
    )
    response = client.post("/ask", json={"question": QUESTION, "language": "en"})
    app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["retriever_used"] == "bm25"
    assert body["degraded"] is True
    assert "HydraDB refused" in body["degraded_reasons"][0]
    assert body["cited"]


def test_ask_rejects_unknown_retriever_and_bad_k(client):
    assert client.post("/ask", json={"question": QUESTION, "retriever": "nope"}).status_code == 422
    assert client.post("/ask", json={"question": QUESTION, "k": 0}).status_code == 422
    assert client.post("/ask", json={"question": ""}).status_code == 422


def test_ask_in_hindi_without_key_is_503_naming_the_variable(client):
    response = client.post("/ask", json={"question": "क्या उपयोगकर्ता निवारण मांग सकता है?"})
    assert response.status_code == 503
    assert "SARVAM_API_KEY" in response.json()["detail"]


@respx.mock(base_url=BASE_URL)
def test_ask_translation_round_trip(respx_mock, history, answerer):
    respx_mock.post("/text-lid").mock(
        return_value=httpx.Response(200, json={"language_code": "hi-IN", "script_code": "Deva"})
    )

    def translate(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body["target_language_code"] == "en-IN":
            text = QUESTION
        else:
            text = f"[hi] {body['input']}"
        return httpx.Response(200, json={"translated_text": text, "source_language_code": "x"})

    route = respx_mock.post("/translate").mock(side_effect=translate)
    client = make_client(
        passages=CORPUS,
        retrievers={"graph": FakeGraphRetriever()},
        answerer=answerer,
        translator=Translator("test-key", backoff=0),
        history=history,
    )
    response = client.post("/ask", json={"question": "क्या उपयोगकर्ता अब भी निवारण मांग सकता है?"})
    app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    body = response.json()
    assert answerer.questions == [QUESTION]
    assert body["language"] == "hi"
    assert body["answer"].startswith("[hi] ")
    assert "[P1]" in body["answer"] and "19.17.2" in body["answer"]
    assert '"is entitled to redress"' in body["answer"]
    assert body["answer_english"].startswith("Yes [P1].")
    assert route.call_count == 2
    sent_back = json.loads(route.calls.last.request.content)["input"]
    assert "19.17.2" not in sent_back and "[P1]" not in sent_back


def test_ask_without_llm_is_503(tmp_path, corpus_dir):
    settings = Settings(NIYAM_DATA_DIR=str(corpus_dir.parent), ANTHROPIC_API_KEY="")
    services = Services(settings, retrievers={"bm25": BM25Retriever(CORPUS)})
    services._answerers[False]._build = _raise  # noqa: SLF001
    services._answerers[True]._build = _raise  # noqa: SLF001
    app.dependency_overrides[get_services] = lambda: services
    response = TestClient(app).post("/ask", json={"question": QUESTION, "language": "en"})
    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json()["dependency"] == "LLM"
    assert "ANTHROPIC_API_KEY" in response.json()["detail"]


def _raise():
    raise RuntimeError("ANTHROPIC_API_KEY is not set")


# Passages and the citation graph


def test_get_passage(client):
    response = client.get("/passages/p-tgt")
    assert response.status_code == 200
    assert response.json() == BY_PID["p-tgt"].model_dump()
    assert client.get("/passages/missing").status_code == 404


def test_references(client):
    body = client.get("/passages/p-src/references").json()
    assert sorted(r["pid"] for r in body["references"]) == ["p-tgt", "p-time"]
    assert {r["passage_id"] for r in body["references"]} == {"19.17.1", "19.17.2"}
    assert client.get("/passages/missing/references").status_code == 404


def test_impact(client):
    one = client.get("/passages/p-time/impact").json()
    assert sorted(r["pid"] for r in one) == ["p-src", "p-tgt"]
    assert all(r["hops"] == 1 for r in one)
    assert client.get("/passages/p-time/impact?hops=3").status_code == 422
    assert client.get("/passages/p-tgt/impact?hops=2").json()[0]["pid"] == "p-src"


def test_graph_routes_are_503_without_a_backend(tmp_path):
    client = make_client(passages=CORPUS)
    response = client.get("/passages/p-src/references")
    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json()["dependency"] == "graph"


# Rule history


def test_amend_history_as_of_and_changes(client):
    amendment = {
        "pid": "p-time",
        "text": "A Payment Service User must notify the provider within 18 months.",
        "effective_date": "2025-04-01",
        "source": "Circular 7/2025",
    }
    response = client.post("/amendments", json=amendment)
    assert response.status_code == 201, response.text
    assert response.json()["version"] == 2
    assert response.json()["previous_version"] == 1

    versions = client.get("/passages/p-time/history").json()["versions"]
    assert [(v["version"], v["status"]) for v in versions] == [(1, "superseded"), (2, "in_force")]

    before = client.get("/passages/p-time/as-of", params={"date": "2025-03-31"}).json()
    after = client.get("/passages/p-time/as-of", params={"date": "2025-04-01"}).json()
    assert "13 months" in before["text"]
    assert "18 months" in after["text"]
    assert client.get("/passages/p-time/as-of", params={"date": "1960-01-01"}).status_code == 404

    changes = client.get("/changes", params={"since": "2025-01-01", "until": "2025-12-31"})
    (change,) = changes.json()["changes"]
    assert change["pid"] == "p-time" and change["source"] == "Circular 7/2025"
    assert "13 months" in change["old_text"]

    recorded = client.get("/changes", params={"since": "2020-01-01", "by": "recorded"}).json()
    assert [c["version"] for c in recorded["changes"]] == [1, 2]
    assert recorded["retired"] == [["p-time", 1]]


def test_history_of_an_unamended_rule(client):
    (only,) = client.get("/passages/p-src/history").json()["versions"]
    assert only["recorded"] is False and only["version"] == 1


def test_history_errors(client):
    bad = {"pid": "missing", "text": "x", "effective_date": "2025-01-01", "source": "C1"}
    assert client.post("/amendments", json=bad).status_code == 404
    bad_date = {"pid": "p-time", "text": "x", "effective_date": "soon", "source": "C1"}
    assert client.post("/amendments", json=bad_date).status_code == 422
    assert client.get("/passages/p-time/as-of").status_code == 422
    assert client.get("/changes", params={"since": "yesterday"}).status_code == 422
    reversed_window = {"since": "2025-02-01", "until": "2025-01-01"}
    assert client.get("/changes", params=reversed_window).status_code == 422


def test_history_store_down_is_503():
    class DownHistory:
        def amend(self, *args):
            raise ConnectionError("HydraDB is not reachable")

    client = make_client(passages=CORPUS, history=DownHistory())
    body = {"pid": "p-time", "text": "x", "effective_date": "2025-01-01", "source": "C1"}
    response = client.post("/amendments", json=body)
    app.dependency_overrides.clear()
    assert response.status_code == 503
    assert "not reachable" in response.json()["detail"]


# Health


def test_health_all_ok(client):
    body = client.get("/health").json()
    assert body["corpus"] == {"ok": True, "detail": "4 passages"}
    assert body["graph"]["ok"] is True
    assert body["llm"]["ok"] is True
    assert body["translator"]["ok"] is False
    assert "SARVAM_API_KEY" in body["translator"]["detail"]
    assert body["status"] == "degraded"


def test_health_with_nothing_built_does_not_crash(tmp_path):
    settings = Settings(NIYAM_DATA_DIR=str(tmp_path), SARVAM_API_KEY="")
    app.dependency_overrides[get_services] = lambda: Services(settings)
    response = TestClient(app).get("/health")
    app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["corpus"]["ok"] is False and "make data" in body["corpus"]["detail"]
    assert body["graph"]["ok"] is False
    assert body["passages"] == 0


def test_native_graph_routes(client):
    response = client.get("/paths?from=p-src&to=p-time")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert [len(path) for path in paths] == [1, 2]
    assert paths[1][0]["evidence"] == EDGE.evidence
    assert client.get("/paths?from=p-time&to=p-src&max_hops=2").json() == {
        "paths": [],
        "message": "no path within 2 hops",
    }
    assert client.get("/paths?from=unknown&to=p-time").status_code == 404
    assert client.get("/paths?from=p-time&to=p-src&max_hops=0").status_code == 422
    assert client.get("/passages/p-time/dependents?hops=4").status_code == 422
    assert client.get("/passages/missing/dependents").status_code == 404
    rules = client.get("/passages/p-time/dependents?hops=3").json()
    assert {rule["pid"] for rule in rules} == {"p-src", "p-tgt"}
    assert rules[0]["text"] == BY_PID[rules[0]["pid"]].text
    assert all(rule["path"][0]["to_pid"] == "p-time" for rule in rules)


def test_connections_use_uncited_intermediate_and_preserve_retrieval_stamp(client):
    from niyam.graph.backend import active_read

    class StampedRetriever(SeedsOnlyRetriever):
        def retrieve(self, question, k=10):
            active_read.get().bookmark = "sgk:1"
            active_read.get().consistency = "causal"
            return super().retrieve(question, k)

    class StampedGraph(MemoryBackend):
        def connections(self, pids):
            active_read.get().bookmark = "sgk:2"
            return super().connections(pids)

    graph = StampedGraph(
        [
            EDGES[1],
            PathStep(
                from_pid="p-time", to_pid="p-tgt", relation="REFERS_TO", evidence="Rule 19.17.2"
            ),
        ]
    )
    client = make_client(
        passages=CORPUS,
        backend=graph,
        answerer=FakeAnswerer(),
        retrievers={"graph": StampedRetriever()},
    )
    body = client.post("/ask", json={"question": QUESTION, "language": "en"}).json()
    assert body["graph_bookmark"] == "sgk:1" and body["graph_consistency"] == "causal"
    assert body["paths"] == []
    assert [s["to_pid"] for s in body["connections"][0]] == ["p-time", "p-tgt"]


def test_read_timeout_falls_back_without_repeating_graph_work(client, answerer):
    from unittest.mock import MagicMock

    from niyam.graph.hydra import HydraBackend
    from niyam.graph.retriever import GraphRetriever

    driver = MagicMock()
    run = driver.session.return_value.__enter__.return_value.run
    run.side_effect = TimeoutError()
    backend = HydraBackend(driver)
    bm25 = BM25Retriever(CORPUS)
    graph = GraphRetriever(bm25, backend, CORPUS)
    client = make_client(
        passages=CORPUS,
        backend=backend,
        answerer=answerer,
        retrievers={"graph": graph, "bm25": bm25},
    )
    body = client.post("/ask", json={"question": QUESTION, "language": "en"}).json()
    assert body["retriever_used"] == "bm25" and body["degraded"]
    assert "timeout" in body["degraded_reasons"][0]
    assert body["graph_bookmark"] is body["graph_consistency"] is None
    run.assert_called_once()
    assert len(answerer.questions) == 1
    assert client.get("/paths?from=p-src&to=p-tgt").status_code == 503


def test_reports(client, tmp_path):
    from unittest.mock import MagicMock

    from niyam.graph.hydra import HydraBackend

    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    session.last_bookmarks.return_value.raw_values = {"sgk:1"}
    session.run.return_value.data.side_effect = [
        [{"sid": "passage:p-time", "n": 2}],
        [{"src": "3 1", "dst": "7 1", "n": 2}, {"src": "3 2", "dst": "7 1", "n": 1}],
    ]
    services = Services(Settings(NIYAM_CACHE_DIR=tmp_path), backend=HydraBackend(driver))
    app.dependency_overrides[get_services] = lambda: services
    assert client.get("/rules/most-cited?limit=0").status_code == 422
    assert client.get("/rules/most-cited?limit=1").json() == {
        "rules": [{"pid": "p-time", "citations": 2}],
        "graph_bookmark": "sgk:1",
    }
    assert client.get("/documents/citations").json() == {
        "documents": [{"from_document_id": 3, "to_document_id": 7, "citations": 3}],
        "graph_bookmark": "sgk:1",
    }


class FakeAdaptiveRetriever:
    name = "graph_adaptive"

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        result = FakeGraphRetriever().retrieve(question, k)
        result.retriever = self.name
        result.meta = {
            "method": "adaptive walk",
            "walk": [
                {
                    "pid": "p-tgt",
                    "admitted": True,
                    "reason": "added: chance 0.900, a free place in the top 10",
                    "chance": 0.9,
                    "via": "p-src",
                    "via_rank": 1,
                    "direction": "cited by the seed",
                    "citation": "Rules 19.17.2",
                    "features": {"keyword": 0.5},
                },
                {
                    "pid": "p-time",
                    "admitted": False,
                    "reason": "not added: chance 0.100 is below 0.900",
                    "chance": 0.1,
                    "via": "p-src",
                    "via_rank": 1,
                    "direction": "cited by the seed",
                    "citation": "Rules 19.17.1",
                    "features": {},
                },
            ],
        }
        return result


def test_ask_returns_the_adaptive_walk_decisions(history, answerer):
    client = make_client(
        passages=CORPUS,
        retrievers={"graph_adaptive": FakeAdaptiveRetriever(), "bm25": BM25Retriever(CORPUS)},
        backend=MemoryBackend(EDGES),
        answerer=answerer,
        translator=EnglishOnly(),
        history=history,
    )
    body = client.post(
        "/ask", json={"question": QUESTION, "language": "en", "retriever": "graph_adaptive"}
    ).json()
    app.dependency_overrides.clear()
    assert body["retriever_used"] == "graph_adaptive"
    assert [(w["pid"], w["admitted"]) for w in body["walk"]] == [("p-tgt", True), ("p-time", False)]
    assert body["walk"][1]["reason"].startswith("not added")
    assert "features" not in body["walk"][0]


def test_ask_has_no_walk_for_the_plain_graph(client):
    body = client.post("/ask", json={"question": QUESTION, "language": "en"}).json()
    assert body["walk"] == []


# Vector-seeded retrievers fall back to their keyword-seeded versions, not to BM25.


def _client(history, answerer, retrievers):
    return make_client(
        passages=CORPUS,
        retrievers=retrievers,
        backend=MemoryBackend(EDGES),
        answerer=answerer,
        translator=EnglishOnly(),
        history=history,
    )


def test_hybrid_adaptive_uses_keyword_adaptive_while_the_index_is_missing(
    monkeypatch, tmp_path, history, answerer
):
    monkeypatch.setenv("NIYAM_VECTOR_ON_DEMAND", "0")
    monkeypatch.setenv("NIYAM_CACHE_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        client = _client(
            history,
            answerer,
            {"graph_adaptive": FakeAdaptiveRetriever(), "bm25": BM25Retriever(CORPUS)},
        )
        body = client.post(
            "/ask",
            json={"question": QUESTION, "language": "en", "retriever": "graph_hybrid_adaptive"},
        ).json()
        health = client.get("/health").json()
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
    assert body["retriever_used"] == "graph_adaptive"
    assert body["degraded"] is True
    assert "still being built" in body["degraded_reasons"][0]
    assert "used 'graph_adaptive'" in body["degraded_reasons"][0]
    assert body["walk"]
    assert health["vector_index"]["ok"] is False


def test_graph_hybrid_falls_back_to_graph_and_keeps_its_links(
    monkeypatch, tmp_path, history, answerer
):
    monkeypatch.setenv("NIYAM_VECTOR_ON_DEMAND", "0")
    monkeypatch.setenv("NIYAM_CACHE_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        client = _client(
            history,
            answerer,
            {"graph": FakeGraphRetriever(), "bm25": BM25Retriever(CORPUS)},
        )
        body = client.post(
            "/ask", json={"question": QUESTION, "language": "en", "retriever": "graph_hybrid"}
        ).json()
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
    assert body["retriever_used"] == "graph"
    assert body["paths"], "links among cited passages are still read"


def test_default_retriever_comes_from_the_environment(monkeypatch):
    from niyam.api.schemas import AskRequest

    assert AskRequest(question="q").retriever == "graph"
    monkeypatch.setenv("NIYAM_DEFAULT_RETRIEVER", "graph_adaptive")
    assert AskRequest(question="q").retriever == "graph_adaptive"
