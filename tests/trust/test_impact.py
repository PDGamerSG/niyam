"""The change impact report: MemoryBackend for citations, embedded Kuzu for reviews,
obligations and rule history, and FastAPI's TestClient for the route."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from trust_fixtures import CORPUS, FakeLLM, make_graph

from niyam.api.app import _unavailable
from niyam.api.deps import DependencyUnavailable, Services, get_services
from niyam.api.routes_reports import router
from niyam.config import Settings
from niyam.graph.backend import MemoryBackend
from niyam.temporal import RuleHistory
from niyam.trust import impact, obligations, review
from niyam.trust.service import TrustService, get_trust
from niyam.types import PathStep

EDGES = [
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-tgt", evidence="Rules 19.17.2"),
    PathStep(from_pid="p-src", relation="REFERS_TO", to_pid="p-time", evidence="Rules 19.17.1"),
    PathStep(from_pid="p-tgt", relation="REFERS_TO", to_pid="p-time", evidence="Rule 19.17.1"),
    PathStep(from_pid="p-other", relation="REFERS_TO", to_pid="p-src", evidence="Rule 19.19.1"),
]
NEW_TEXT = "A Payment Service User must notify the provider within 18 months."


class DownBackend(MemoryBackend):
    def dependents(self, pid, hops=3):
        raise RuntimeError("HydraDB query failed. connection refused")


def make_app() -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(DependencyUnavailable, _unavailable)
    app.include_router(router)
    return app


@pytest.fixture
def setup(tmp_path):
    settings = Settings(NIYAM_RESULTS_DIR=tmp_path / "results")
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    trust = TrustService(settings, graph=graph, llm=FakeLLM())
    services = Services(settings, passages=CORPUS, backend=MemoryBackend(EDGES), history=history)
    app = make_app()
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: trust
    try:
        yield TestClient(app), services, graph, history
    finally:
        history.close()
        graph.close()


def test_rule_with_dependents(setup):
    client, services, graph, history = setup
    # One stored obligation on a dependent, one review, one amendment of the rule.
    p_src = services.passage("p-src")
    obligations.extract_and_store(graph, p_src, FakeLLM(), "test-model")
    review.review(graph, "p-src", "p-time", "Asha Rao", "approve", "Checked")
    history.amend("p-time", NEW_TEXT, date(2025, 4, 1), "Circular 7/2025")

    response = client.get("/passages/p-time/impact-report", params={"hops": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["pid"] == "p-time"
    assert body["rule"] == {
        "document": 3,
        "passage_id": "19.17.1",
        "quote": "A Payment Service User must notify the provider within 13 months.",
    }
    assert body["hops"] == 2
    assert body["graph_bookmark"] is None  # MemoryBackend has no bookmark
    deps = {d["pid"]: d for d in body["dependents"]}
    assert set(deps) == {"p-src", "p-tgt", "p-other"}
    assert deps["p-src"]["hops"] == 1 and deps["p-tgt"]["hops"] == 1
    assert deps["p-other"]["hops"] == 2
    assert deps["p-src"]["citing_words"] == "Rules 19.17.1"
    assert deps["p-src"]["path"][0]["review"]["status"] == "approved"
    assert deps["p-src"]["path"][0]["review"]["reviewer"] == "Asha Rao"
    assert deps["p-tgt"]["path"][0]["review"] is None
    assert [s["to_pid"] for s in deps["p-other"]["path"]] == ["p-src", "p-time"]
    assert deps["p-other"]["path"][1]["review"]["status"] == "approved"

    (ob,) = body["obligations"]
    assert ob["pid"] == "p-src" and ob["actor"] == "Payment Service Provider"
    (change,) = body["changes"]
    assert change["kind"] == "amended" and change["pid"] == "p-time"
    assert change["date"].startswith("2025-04-01")
    assert "Circular 7/2025" in change["summary"] and "18 months" in change["summary"]
    assert body["counts"] == {"dependents": 3, "obligations": 1, "changes": 1}
    assert "| Document 3, passage 19.19.1.(1) | 1 | Rules 19.17.1 |" in body["markdown"]

    # A change before `since` is left out. With one hop p-other drops out.
    later = client.get(
        "/passages/p-time/impact-report", params={"hops": 1, "since": "2025-06-01"}
    ).json()
    assert later["changes"] == [] and later["since"].startswith("2025-06-01")
    assert {d["pid"] for d in later["dependents"]} == {"p-src", "p-tgt"}


def test_rule_with_no_dependents(setup):
    client, *_ = setup
    body = client.get("/passages/p-other/impact-report").json()
    assert body["dependents"] == [] and body["obligations"] == [] and body["changes"] == []
    assert body["counts"] == {"dependents": 0, "obligations": 0, "changes": 0}
    assert "No rule cites this rule within 3 hops." in body["markdown"]


def test_markdown_format(setup):
    client, _, graph, _ = setup
    review.review(graph, "p-tgt", "p-time", "Ben", "reject", "Wrong rule")
    response = client.get("/passages/p-time/impact-report", params={"format": "markdown"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == 'attachment; filename="impact-19.17.1.md"'
    text = response.text
    assert text.startswith("# Change impact report: Document 3, passage 19.17.1")
    assert "> A Payment Service User must notify the provider within 13 months." in text
    assert "| Rule | Hops | Citing words | Path (passages) | Review of each edge |" in text
    assert "| 19.17.2 -> 19.17.1 | rejected by Ben |" in text
    assert "## Obligations to re-check (0)" in text
    assert "Graph bookmark: `none`" in text
    assert text.rstrip().endswith(impact.NOTICE)


def test_unknown_passage_and_bad_input(setup):
    client, *_ = setup
    assert client.get("/passages/nope/impact-report").status_code == 404
    assert client.get("/passages/p-time/impact-report?hops=4").status_code == 422
    assert client.get("/passages/p-time/impact-report?since=soon").status_code == 422
    assert client.get("/passages/p-time/impact-report?format=pdf").status_code == 422


def test_graph_down(tmp_path):
    settings = Settings(NIYAM_RESULTS_DIR=tmp_path / "results")
    graph = make_graph(tmp_path)
    history = RuleHistory.local(passages=CORPUS)
    trust = TrustService(settings, graph=graph, llm=FakeLLM())
    services = Services(settings, passages=CORPUS, backend=DownBackend(EDGES), history=history)
    app = make_app()
    app.dependency_overrides[get_services] = lambda: services
    app.dependency_overrides[get_trust] = lambda: trust
    try:
        response = TestClient(app).get("/passages/p-time/impact-report")
    finally:
        history.close()
        graph.close()
    assert response.status_code == 503
    assert response.json()["dependency"] == "graph"
    assert "connection refused" in response.json()["detail"]


def test_trust_graph_down():
    class Broken:
        class entities:  # noqa: N801
            @staticmethod
            def iterate(**_):
                raise OSError("store closed")

        class decisions:  # noqa: N801
            @staticmethod
            def iterate(**_):
                raise OSError("store closed")

    with RuleHistory.local(passages=CORPUS) as history:
        with pytest.raises(impact.SourceUnavailable) as caught:
            impact.build_report(
                "p-time",
                passages={p.pid: p for p in CORPUS},
                backend=MemoryBackend(EDGES),
                trust_graph=Broken(),
                history=history,
                now=datetime(2026, 12, 15, tzinfo=UTC),
            )
    assert caught.value.dependency == "trust graph"
